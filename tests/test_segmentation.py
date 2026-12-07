#!/usr/bin/env python3
"""Tests for taxonomy loading, prompt assembly and segmentation validation.

The validation tests matter most: they are what stops a model's invented label
from reaching a CSV column or a Supabase row.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from firm_analyzer.core import segmentation as seg  # noqa: E402


@pytest.fixture(scope="module")
def taxonomy():
    return seg.load_taxonomy()


def test_taxonomy_loads_with_all_axes(taxonomy):
    for axis in ("sectors", "verticals", "business_models", "value_chain", "profile"):
        assert taxonomy[axis]


def test_sector_ids_are_unique(taxonomy):
    ids = seg.sector_ids(taxonomy)
    assert len(ids) == len(set(ids))
    assert "ict_software" in ids
    assert "semiconductor_hardware" in ids


def test_subsector_ids_are_globally_unique(taxonomy):
    """Subsector ids double as labels in flat CSV columns, so they must not collide."""
    seen = []
    for sector in taxonomy["sectors"]:
        for sub in sector.get("subsectors") or []:
            seen.append(sub["id"])
    assert len(seen) == len(set(seen)), "duplicate subsector id in taxonomy.yml"


def test_every_sector_maps_to_a_legacy_category(taxonomy):
    for sector in taxonomy["sectors"]:
        assert sector.get("legacy_category"), f"{sector['id']} has no legacy_category"


def test_digest_includes_ids_keywords_and_rules(taxonomy):
    digest = seg.taxonomy_digest(taxonomy)
    assert "ict_software" in digest
    assert "fabless_design" in digest
    assert "구분기준" in digest       # per-sector tie-breaks
    assert "주된 산업활동" in digest  # global KSIC rule


def test_prompt_contains_the_firm_and_the_contract(taxonomy):
    prompt = seg.build_segmentation_prompt(
        "테스트반도체", [{"title": "팹리스 기업", "url": "https://example.com"}], taxonomy
    )
    assert "테스트반도체" in prompt
    assert '"segmentation"' in prompt
    assert "example.com" in prompt


# --- Validation ------------------------------------------------------------

def test_valid_payload_passes_through(taxonomy):
    result = seg.validate_segmentation(
        {
            "sector": "semiconductor_hardware",
            "subsector": "fabless_design",
            "verticals": ["chip_design", "ai_ml"],
            "business_model": "component_supplier",
            "value_chain": "parts",
            "profile": {"size_tier": "startup", "rnd_intensity": "high", "research_role": "applied_dev"},
            "confidence": {"sector": "high", "verticals": "medium"},
            "evidence": {"sector": "NPU 설계 IP를 라이선스한다."},
            "signals": ["팹리스", "NPU"],
        },
        taxonomy,
    )
    assert result["sector"] == "semiconductor_hardware"
    assert result["subsector"] == "fabless_design"
    assert result["verticals"] == ["chip_design", "ai_ml"]
    assert result["profile"]["rnd_intensity"] == "high"
    assert result["confidence"]["sector"] == "high"
    # Axes the model left out default to low rather than being dropped.
    assert result["confidence"]["business_model"] == "low"


def test_wrapped_payload_is_unwrapped(taxonomy):
    result = seg.validate_segmentation({"segmentation": {"sector": "finance"}}, taxonomy)
    assert result["sector"] == "finance"


def test_invented_labels_are_replaced(taxonomy):
    result = seg.validate_segmentation(
        {
            "sector": "quantum_banking",
            "verticals": ["telepathy", "ai_ml"],
            "business_model": "vibes",
            "value_chain": "somewhere",
            "profile": {"size_tier": "huge"},
        },
        taxonomy,
    )
    assert result["sector"] == seg.FALLBACK_SECTOR
    assert result["verticals"] == ["ai_ml"]
    assert result["business_model"] == "unknown"
    assert result["value_chain"] == "unknown"
    assert result["profile"]["size_tier"] == "unknown"


def test_subsector_from_another_sector_is_dropped(taxonomy):
    result = seg.validate_segmentation(
        {"sector": "finance", "subsector": "fabless_design"}, taxonomy
    )
    assert result["sector"] == "finance"
    assert result["subsector"] is None


def test_sector_is_recovered_from_a_valid_subsector(taxonomy):
    result = seg.validate_segmentation({"subsector": "drug_discovery"}, taxonomy)
    assert result["sector"] == "bio_health"
    assert result["subsector"] == "drug_discovery"


def test_verticals_are_capped_and_deduplicated(taxonomy):
    result = seg.validate_segmentation(
        {"sector": "ict_software",
         "verticals": ["ai_ml", "ai_ml", "genai_llm", "nlp_speech", "computer_vision"]},
        taxonomy,
    )
    assert result["verticals"] == ["ai_ml", "genai_llm", "nlp_speech"]


def test_none_vertical_is_stripped(taxonomy):
    result = seg.validate_segmentation(
        {"sector": "ict_software", "verticals": ["none"]}, taxonomy
    )
    assert result["verticals"] == []


def test_scalar_shapes_are_accepted(taxonomy):
    """Models sometimes answer with a string where the contract says object/list."""
    result = seg.validate_segmentation(
        {"sector": "finance", "verticals": "ai_ml", "confidence": "high",
         "evidence": "자산운용 매출이 대부분이다.", "signals": "퀀트"},
        taxonomy,
    )
    assert result["verticals"] == ["ai_ml"]
    assert result["confidence"]["sector"] == "high"
    assert result["evidence"] == {"overall": "자산운용 매출이 대부분이다."}
    assert result["signals"] == ["퀀트"]


def test_junk_input_degrades_instead_of_raising(taxonomy):
    for junk in (None, "nope", [], 42):
        result = seg.validate_segmentation(junk, taxonomy)
        assert result["sector"] in seg.sector_ids(taxonomy)
        assert result["confidence"]["sector"] == "low"


# --- Mapping and rendering -------------------------------------------------

def test_legacy_category_mapping(taxonomy):
    valid = {"finance", "healthcare", "ai_ml", "general"}
    assert seg.legacy_category({"sector": "finance"}, taxonomy, valid) == "finance"
    assert seg.legacy_category({"sector": "bio_health"}, taxonomy, valid) == "healthcare"
    assert seg.legacy_category({"sector": "ict_software"}, taxonomy, valid) == "ai_ml"
    assert seg.legacy_category({"sector": "chem_materials_energy"}, taxonomy, valid) == "general"


# --- Viewer axis (fields) ---------------------------------------------------

def test_fields_cover_every_subsector_once(taxonomy):
    subsectors = {sub["id"] for sector in taxonomy["sectors"] for sub in sector["subsectors"]}
    subs = [sub for group in taxonomy["fields"] for sub in group["subs"]]
    defaults = [item for sub in subs for item in sub.get("subsectors") or []]
    assert sorted(defaults) == sorted(subsectors)
    assert len({sub["id"] for sub in subs}) == len(subs)
    # A group id is a result folder, so it must be a category the sectors map to as well.
    assert {g["id"] for g in taxonomy["fields"]} == {s["legacy_category"] for s in taxonomy["sectors"]}


def test_default_field_agrees_with_the_sectors_category(taxonomy):
    """Only a named field moves a firm out of its sector's folder."""
    for sector in taxonomy["sectors"]:
        for sub in sector["subsectors"]:
            field = seg.default_field(sector["id"], sub["id"], taxonomy)
            assert field["sub"] and field["group"] == sector["legacy_category"], sub["id"]


def test_medical_ai_is_filed_under_ai(taxonomy):
    record = seg.validate_segmentation(
        {"sector": "bio_health", "subsector": "digital_health", "field": {"sub": "medical_ai"}}, taxonomy)
    assert record["field"] == {"group": "ai_ml", "sub": "medical_ai"}
    assert record["sector"] == "bio_health"
    assert seg.legacy_category(record, taxonomy) == "ai_ml"
    assert "AI·소프트웨어 (`ai_ml`) › 의료 AI (`medical_ai`)" in seg.segmentation_markdown(record, taxonomy)
    assert seg.segmentation_columns(record)["field_sub"] == "medical_ai"
    assert seg.validate_segmentation(record, taxonomy) == record


@pytest.mark.parametrize("raw, expected", [
    (None, {"group": "healthcare", "sub": "health_it"}),
    ("medical_ai", {"group": "ai_ml", "sub": "medical_ai"}),
    ({"group": "healthcare", "sub": "medical_ai"}, {"group": "ai_ml", "sub": "medical_ai"}),
    ({"group": "healthcare", "sub": "없는 분야"}, {"group": "healthcare", "sub": "health_it"}),
    ({"group": "ai_ml", "sub": None}, {"group": "ai_ml", "sub": None}),
    ({"group": "healthcare", "sub": None}, {"group": "healthcare", "sub": None}),
    ({"group": "healthcare"}, {"group": "healthcare", "sub": "health_it"}),
    ({"group": "nope"}, {"group": "healthcare", "sub": "health_it"}),
])
def test_field_falls_back_to_the_subsector(taxonomy, raw, expected):
    record = seg.validate_segmentation(
        {"sector": "bio_health", "subsector": "digital_health", "field": raw}, taxonomy)
    assert record["field"] == expected


def test_digest_and_contract_include_fields(taxonomy):
    digest = seg.taxonomy_digest(taxonomy)
    assert "축 7" in digest and "medical_ai — 의료 AI" in digest
    assert '"field": {"group"' in seg.output_contract(taxonomy)


def test_taxonomy_without_fields_still_works(taxonomy):
    older = {key: value for key, value in taxonomy.items() if key != "fields"}
    record = seg.validate_segmentation({"sector": "bio_health", "field": {"sub": "medical_ai"}}, older)
    assert "field" not in record
    assert seg.legacy_category(record, older) == "healthcare"
    assert "축 7" not in seg.taxonomy_digest(older)


def test_legacy_category_respects_a_customised_category_list(taxonomy):
    """A config that dropped `general` must still get a directory that exists."""
    assert seg.legacy_category({"sector": "ict_software"}, taxonomy, {"finance"}) == "finance"


def test_markdown_renders_korean_labels(taxonomy):
    segmentation = seg.validate_segmentation(
        {"sector": "semiconductor_hardware", "subsector": "fabless_design",
         "verticals": ["chip_design"], "business_model": "component_supplier",
         "value_chain": "parts", "signals": ["팹리스"],
         "evidence": {"sector": "설계 전문"}},
        taxonomy,
    )
    markdown = seg.segmentation_markdown(segmentation, taxonomy)
    assert "반도체·전자부품" in markdown
    assert "반도체 설계(팹리스)" in markdown
    assert "`fabless_design`" in markdown
    assert "팹리스" in markdown
    assert "설계 전문" in markdown


def test_columns_are_flat_scalars(taxonomy):
    segmentation = seg.validate_segmentation(
        {"sector": "ict_software", "verticals": ["ai_ml", "genai_llm"]}, taxonomy
    )
    columns = seg.segmentation_columns(segmentation)
    assert columns["verticals"] == "ai_ml|genai_llm"
    assert all(isinstance(value, str) for value in columns.values())


# --- 사람인 업종 axis (job_industry) ----------------------------------------

def test_job_industry_tree_mirrors_saramin(taxonomy):
    block = taxonomy["job_industry"]
    assert block["source"].startswith("https://www.saramin.co.kr/")
    assert block["captured_at"]
    names = {g["name"] for g in seg.job_industry_groups(taxonomy)}
    assert {"IT·웹·통신", "제조·화학", "의료·제약·복지", "기관·협회", "교육업"} <= names
    assert "mfg_semi_optics_lcd" in seg.job_industry_sub_ids(taxonomy, "manufacturing_chem")


def test_job_industry_ids_are_unique(taxonomy):
    groups = seg.job_industry_group_ids(taxonomy)
    subs = [s["id"] for g in seg.job_industry_groups(taxonomy) for s in g.get("subs") or []]
    assert len(groups) == len(set(groups))
    assert len(subs) == len(set(subs)), "duplicate 사람인 sub id in taxonomy.yml"


def test_digest_and_contract_include_job_industry(taxonomy):
    digest = seg.taxonomy_digest(taxonomy)
    assert "사람인 업종" in digest
    assert "it_solution_si" in digest
    assert "registered_industry" in digest  # the KSIC-is-evidence-only rule
    contract = seg.output_contract(taxonomy)
    assert '"job_industry"' in contract
    assert '"registered_industry"' in contract


def test_valid_job_industry_passes_through(taxonomy):
    result = seg.validate_segmentation(
        {"job_industry": {"group": "manufacturing_chem", "sub": "mfg_semi_optics_lcd"},
         "confidence": {"job_industry": "high"},
         "registered_industry": " 기타 공학 연구개발업 ",
         "researched_at": "2026-11-14T23:50:00+09:00",
         "method_version": "deep-research-v1"},
        taxonomy,
    )
    assert result["job_industry"] == {"group": "manufacturing_chem", "sub": "mfg_semi_optics_lcd"}
    assert result["confidence"]["job_industry"] == "high"
    assert result["registered_industry"] == "기타 공학 연구개발업"
    assert result["researched_at"] == "2026-11-14T23:50:00+09:00"
    assert result["method_version"] == "deep-research-v1"


def test_job_industry_group_is_recovered_from_a_valid_sub(taxonomy):
    result = seg.validate_segmentation({"job_industry": {"sub": "med_pharma_bio"}}, taxonomy)
    assert result["job_industry"] == {"group": "medical_pharma_welfare", "sub": "med_pharma_bio"}
    flat = seg.validate_segmentation({"job_industry": "it_security"}, taxonomy)
    assert flat["job_industry"] == {"group": "it_web_telecom", "sub": "it_security"}


def test_job_industry_sub_from_another_group_is_dropped(taxonomy):
    result = seg.validate_segmentation(
        {"job_industry": {"group": "it_web_telecom", "sub": "mfg_semi_optics_lcd"}}, taxonomy
    )
    assert result["job_industry"] == {"group": "it_web_telecom", "sub": None}


def test_invented_or_missing_job_industry_becomes_unknown(taxonomy):
    for raw in ({"group": "우주항공상사", "sub": "x"}, None, 42):
        result = seg.validate_segmentation({"job_industry": raw}, taxonomy)
        assert result["job_industry"] == {"group": "unknown", "sub": None}
        assert result["confidence"]["job_industry"] == "low"


def test_validation_is_idempotent_with_provenance(taxonomy):
    """A saved segmentation.json must survive re-validation unchanged."""
    first = seg.validate_segmentation(
        {"job_industry": {"group": "it_web_telecom", "sub": "it_solution_si"},
         "sector": "ict_software", "subsector": "data_ai_solution", "verticals": ["ai_ml"],
         "business_model": "b2b_solution", "value_chain": "system_integration",
         "confidence": "medium", "evidence": {"job_industry": "기업 고객에 AI 솔루션을 판매한다."},
         "researched_at": "2026-11-14T23:50:00+09:00", "method_version": "deep-research-v1",
         "taxonomy_version": "3"},
        taxonomy,
    )
    assert first["taxonomy_version"] == "3"
    assert seg.validate_segmentation(first, taxonomy) == first


def test_publishers_and_online_databases_have_labels(taxonomy):
    """Taxonomy v3: a content seller and an online database no longer need a near miss."""
    raw = {"job_industry": {"group": "it_web_telecom", "sub": "it_portal_content"},
           "sector": "comms_media", "subsector": "publishing_info", "verticals": [],
           "business_model": "content_sales", "value_chain": "service_operation"}
    result = seg.validate_segmentation(raw, taxonomy)
    assert result["subsector"] == "publishing_info"
    assert result["business_model"] == "content_sales"
    digest = seg.taxonomy_digest(taxonomy)
    assert "content_sales" in digest and "publishing_info" in digest


@pytest.mark.parametrize("raw", [
    # Taxonomy v4: labels for gaps the deep-research pilot recorded under v3.
    {"sector": "ict_software", "subsector": "consumer_internet", "business_model": "b2c_service"},
    {"sector": "comms_media", "subsector": "adtech", "business_model": "affiliate_service"},
    {"sector": "consumer_commerce", "subsector": "mobility_service", "business_model": "managed_service"},
    {"sector": "consumer_commerce", "subsector": "ecommerce_platform", "business_model": "own_brand_goods"},
    {"sector": "ict_software", "subsector": "security", "business_model": "resale_distribution"},
    {"sector": "semiconductor_hardware", "subsector": "design_service_eda", "business_model": "rnd_service"},
    {"sector": "bio_health", "subsector": "research_tools", "business_model": "hardware_product"},
    {"sector": "mobility_machinery", "subsector": "marine_shipbuilding", "business_model": "b2b_solution"},
    {"sector": "chem_materials_energy", "subsector": "power_generation", "business_model": "si_consulting"},
])
def test_v4_gap_labels_validate_unchanged(taxonomy, raw):
    result = seg.validate_segmentation({**raw, "verticals": ["geospatial_space"]}, taxonomy)
    for key, value in raw.items():
        assert result[key] == value
    assert result["verticals"] == ["geospatial_space"]


@pytest.mark.parametrize("raw", [
    # Taxonomy v5: labels for gaps the deep-research batches recorded under v4.
    {"sector": "semiconductor_hardware", "subsector": "quantum_hardware", "business_model": "hardware_product"},
    {"sector": "comms_media", "subsector": "content_entertainment", "business_model": "commissioned_production"},
    {"sector": "bio_health", "subsector": "drug_discovery", "business_model": "pre_revenue"},
    {"sector": "comms_media", "subsector": "publishing_info", "business_model": "oem_odm"},
    {"sector": "research_institute", "subsector": "testing_certification", "business_model": "si_consulting",
     "job_industry": {"group": "institution_association", "sub": "org_research_consulting"}},
    {"sector": "construction_infra", "subsector": "geospatial", "business_model": "si_consulting",
     "job_industry": {"group": "construction", "sub": "const_civil"}},
])
def test_v5_gap_labels_validate_unchanged(taxonomy, raw):
    result = seg.validate_segmentation({**raw, "verticals": ["quantum"]}, taxonomy)
    for key, value in raw.items():
        assert result[key] == value
    assert result["verticals"] == ["quantum"]


@pytest.mark.parametrize("raw", [
    # Taxonomy v6: labels for gaps the non-AI batches recorded under v5.
    {"sector": "semiconductor_hardware", "subsector": "it_devices", "business_model": "hardware_product"},
    {"sector": "bio_health", "subsector": "pharma_manufacturing", "business_model": "own_brand_goods"},
    {"sector": "construction_infra", "subsector": "construction_engineering", "business_model": "rental_leasing"},
    {"sector": "bio_health", "subsector": "diagnostics_device", "business_model": "rnd_service"},
])
def test_v6_gap_labels_validate_unchanged(taxonomy, raw):
    result = seg.validate_segmentation({**raw, "verticals": ["mems_microfluidics"]}, taxonomy)
    for key, value in raw.items():
        assert result[key] == value
    assert result["verticals"] == ["mems_microfluidics"]


@pytest.mark.parametrize("raw", [
    # Taxonomy v7: labels for gaps the non-AI batches recorded under v6.
    {"sector": "bio_health", "subsector": "drug_discovery", "business_model": "pre_revenue"},
    {"sector": "bio_health", "subsector": "diagnostics_device", "business_model": "hardware_product"},
    {"sector": "chem_materials_energy", "subsector": "power_generation", "business_model": "hardware_product",
     "job_industry": {"group": "manufacturing_chem", "sub": "mfg_petro_chem_energy"}},
    {"sector": "construction_infra", "subsector": "construction_engineering", "business_model": "si_consulting",
     "job_industry": {"group": "construction", "sub": "const_env_facility"}},
    {"sector": "consumer_commerce", "subsector": "education", "business_model": "b2c_service",
     "job_industry": {"group": "education", "sub": "edu_vocational"}},
])
def test_v7_gap_labels_validate_unchanged(taxonomy, raw):
    result = seg.validate_segmentation({**raw, "verticals": ["therapeutic_modality"]}, taxonomy)
    for key, value in raw.items():
        assert result[key] == value
    assert result["verticals"] == ["therapeutic_modality"]


def test_v7_new_ids_reach_the_prompt(taxonomy):
    digest = seg.taxonomy_digest(taxonomy)
    assert "therapeutic_modality" in digest
    assert "진단·치료 의료기기" in digest
    assert "동물용 의약품" in digest


def test_v6_new_ids_reach_the_prompt(taxonomy):
    digest = seg.taxonomy_digest(taxonomy)
    for new_id in ("it_devices", "pharma_manufacturing", "rental_leasing", "mems_microfluidics"):
        assert new_id in digest
    assert "반도체·전자부품·IT기기" in digest


def test_v5_new_ids_reach_the_prompt(taxonomy):
    digest = seg.taxonomy_digest(taxonomy)
    for new_id in ("quantum_hardware", "commissioned_production", "pre_revenue"):
        assert new_id in digest
    assert "출판·인쇄·정보DB" in digest


def test_taxonomy_without_job_industry_still_works(taxonomy):
    stripped = {k: v for k, v in taxonomy.items() if k != "job_industry"}
    assert not seg.has_job_industry(stripped)
    result = seg.validate_segmentation({"sector": "finance"}, stripped)
    assert "job_industry" not in result
    assert "job_industry" not in result["confidence"]
    assert '"job_industry"' not in seg.output_contract(stripped)


def test_job_industry_renders_and_flattens(taxonomy):
    segmentation = seg.validate_segmentation(
        {"job_industry": {"group": "manufacturing_chem", "sub": "mfg_semi_optics_lcd"},
         "sector": "semiconductor_hardware", "registered_industry": "기타 공학 연구개발업"},
        taxonomy,
    )
    markdown = seg.segmentation_markdown(segmentation, taxonomy)
    assert "사람인 업종" in markdown
    assert "제조·화학" in markdown and "반도체·광학·LCD" in markdown
    assert "기타 공학 연구개발업" in markdown
    columns = seg.segmentation_columns(segmentation)
    assert columns["job_industry_group"] == "manufacturing_chem"
    assert columns["job_industry_sub"] == "mfg_semi_optics_lcd"
    assert columns["registered_industry"] == "기타 공학 연구개발업"
