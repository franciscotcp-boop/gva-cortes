from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_adjudicaciones as updater


class CenterOverrideTests(unittest.TestCase):
    def test_vila_real_uses_the_official_casing(self) -> None:
        self.assertEqual(updater.display_place("VILA-REAL"), "Vila-real")

    def test_legacy_vila_real_labels_are_migrated(self) -> None:
        data = {
            "center_format": updater.CENTER_FORMAT,
            "cut_format": updater.CUT_FORMAT,
            "centers": [["12000000", "CEIP de Vila-Real"] + [""] * 9 + ["Vila-Real"]],
            "cuts": {
                "inicio": {"rows": [["12000000", "128", 1, "Primaria", "CEIP de Vila-Real", "VILA-REAL"]]},
                "curso": {"rows": []},
            },
        }

        self.assertTrue(updater.canonicalize_vila_real_data(data))
        self.assertEqual(data["centers"][0][1], "CEIP de Vila-real")
        self.assertEqual(data["centers"][0][11], "Vila-real")
        self.assertEqual(data["cuts"]["inicio"]["rows"][0][4], "CEIP de Vila-real")
        self.assertEqual(data["cuts"]["inicio"]["rows"][0][5], "Vila-real")
        self.assertFalse(updater.canonicalize_vila_real_data(data))

    def test_override_file_is_valid_and_unique(self) -> None:
        rows = updater.load_center_overrides()
        codes = [str(row[0]) for row in rows]

        self.assertGreaterEqual(len(rows), 26)
        self.assertEqual(len(codes), len(set(codes)))
        self.assertIn("03017382", codes)
        self.assertIn("03017436", codes)
        self.assertIn("03021750", codes)
        self.assertIn("03022092", codes)
        self.assertIn("12008624", codes)
        self.assertIn("12006895", codes)
        self.assertIn("03019020", codes)
        self.assertIn("46900080", codes)

    def test_cheste_residential_center_keeps_verified_contact_and_location(self) -> None:
        row = next(row for row in updater.load_center_overrides() if row[0] == "46900080")
        self.assertEqual(row[1], "Centro Residencial de Cheste")
        self.assertEqual(row[6], "46380")
        self.assertEqual(row[7], "961839018")
        self.assertEqual(row[8], "46900080.secretaria@edu.gva.es")
        self.assertEqual(row[9], "https://centroresidenciascheste.es/")
        self.assertEqual(row[11], "Cheste")
        self.assertEqual(row[14:16], [39.4828, -0.6427])

    def test_alicante_hospital_unit_keeps_verified_location(self) -> None:
        row = next(row for row in updater.load_center_overrides() if row[0] == "03019020")
        self.assertEqual(row[5], "CL. PINTOR BAEZA, 12")
        self.assertEqual(row[8], "03019020@edu.gva.es")
        self.assertEqual(row[14:16], [38.3632, -0.4862])

    def test_alicante_day_hospital_has_its_own_location(self) -> None:
        rows = {r[0]: r for r in updater.load_center_overrides()}
        self.assertEqual(rows["03022165"][5], "C/ Hogar Provincial, 12")
        self.assertEqual(rows["03022165"][14:16], [38.38559, -0.45276])
        self.assertNotEqual(rows["03022165"][14:16], rows["03019020"][14:16])

    def test_sant_joan_de_moro_extension_keeps_official_coordinates(self) -> None:
        row = next(row for row in updater.load_center_overrides() if row[0] == "12006895")
        self.assertEqual(row[5], "PL. JUAN RENAU, 15")
        self.assertEqual(row[14:16], [40.0607, -0.13755])

    def test_merge_replaces_existing_rows_and_adds_missing_rows(self) -> None:
        existing = [["A", "Original"] + [""] * 14]
        replacement = ["A", "Corregido"] + [""] * 12 + [39.0, -0.4]
        addition = ["B", "Nuevo"] + [""] * 12 + [40.0, 0.1]

        merged = updater.merge_center_overrides(existing, [replacement, addition])
        by_code = {row[0]: row for row in merged}

        self.assertEqual(len(merged), 2)
        self.assertEqual(by_code["A"], replacement)
        self.assertEqual(by_code["B"], addition)

    def test_load_centers_keeps_overrides_when_guide_is_unavailable(self) -> None:
        override = ["MANUAL", "Centro manual"] + [""] * 12 + [39.0, -0.4]
        with patch.object(updater, "http_get", side_effect=TimeoutError("sin guia")), patch.object(
            updater,
            "load_center_overrides",
            return_value=[override],
        ):
            centers, by_code = updater.load_centers([])

        self.assertEqual(centers, [override])
        self.assertEqual(by_code["MANUAL"]["name"], "Centro manual")

    def test_load_centers_keeps_overrides_after_a_guide_refresh(self) -> None:
        csv_data = (
            "codcen,cod_estado,dlibre,dgenerica_cas,dgenerica_val,regimen,direccion,codpos,telef,mail,web,"
            "noms_mun,localidad_oficial,comarca,provincia,latitud,longitud\n"
            "GUIA,A,Centro guia,Centro Público,Centre Públic,Público,Calle 1,46000,960000000,guia@example.es,,"
            "València,,València,València/Valencia,39.4,-0.4\n"
        ).encode("utf-8")
        override = ["MANUAL", "Centro manual"] + [""] * 12 + [39.0, -0.5]
        with patch.object(updater, "http_get", return_value=csv_data), patch.object(
            updater,
            "load_center_overrides",
            return_value=[override],
        ):
            centers, by_code = updater.load_centers([])

        self.assertEqual({row[0] for row in centers}, {"GUIA", "MANUAL"})
        self.assertEqual(set(by_code), {"GUIA", "MANUAL"})

    def test_every_cut_center_has_a_geolocated_center_record(self) -> None:
        data = json.loads(updater.DATA_PATH.read_text(encoding="utf-8"))
        centers = {str(row[0]): row for row in data["centers"]}
        cut_codes = {
            str(row[0])
            for period in ("inicio", "curso")
            for row in data["cuts"][period]["rows"]
        }

        self.assertEqual(cut_codes - centers.keys(), set())
        for code in cut_codes:
            self.assertTrue(all(isinstance(centers[code][index], (int, float)) for index in (14, 15)))


class CenterWebsiteOverrideTests(unittest.TestCase):
    def test_web_override_file_is_valid_and_blocks_removed_site(self) -> None:
        websites = updater.load_center_web_overrides()

        self.assertEqual(len(websites), 745)
        self.assertEqual(sum(url is not None for url in websites.values()), 744)
        self.assertIsNone(websites["03003644"])
        self.assertEqual(
            websites["12003699"],
            "https://portal.edu.gva.es/ceip_blasco_castello/",
        )

    def test_web_overrides_change_only_the_web_fields(self) -> None:
        first = ["03000001", "Centro uno"] + [""] * 14
        second = ["03000002", "Centro dos"] + [""] * 14
        first[5] = "Calle original"
        first[9] = "https://example.test/anterior/"
        first[10] = "https://example.test/val/"
        second[9] = "https://example.test/eliminada/"
        second[10] = "https://example.test/eliminada-val/"

        merged = updater.merge_center_web_overrides(
            [first, second],
            {
                "03000001": "https://portal.edu.gva.es/03000001/",
                "03000002": None,
                "99999999": "https://portal.edu.gva.es/99999999/",
            },
        )
        by_code = {row[0]: row for row in merged}

        self.assertEqual(by_code["03000001"][5], "Calle original")
        self.assertEqual(by_code["03000001"][9], "https://portal.edu.gva.es/03000001/")
        self.assertEqual(by_code["03000001"][10], "https://example.test/val/")
        self.assertEqual(by_code["03000002"][9:11], ["", ""])
        self.assertEqual(len(merged), 2)

    def test_invalid_web_override_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "webs.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "websites": {"03000001": "javascript:alert(1)"},
                        "blocked": {},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                updater.load_center_web_overrides(path)

    def test_load_centers_keeps_web_override_without_guide(self) -> None:
        existing = ["03000001", "Centro existente"] + [""] * 12 + [39.0, -0.4]
        with patch.object(updater, "http_get", side_effect=TimeoutError("sin guia")), patch.object(
            updater,
            "load_center_overrides",
            return_value=[],
        ), patch.object(
            updater,
            "load_center_web_overrides",
            return_value={"03000001": "https://portal.edu.gva.es/03000001/"},
        ):
            centers, _ = updater.load_centers([existing])

        self.assertEqual(centers[0][9], "https://portal.edu.gva.es/03000001/")

    def test_load_centers_keeps_web_override_after_guide_refresh(self) -> None:
        csv_data = (
            "codcen,cod_estado,dlibre,dgenerica_cas,dgenerica_val,regimen,direccion,codpos,telef,mail,web,"
            "noms_mun,localidad_oficial,comarca,provincia,latitud,longitud\n"
            "03000001,A,Centro guia,Centro Publico,Centre Public,Publico,Calle 1,03000,960000000,"
            "centro@example.es,,Alacant,,Alacanti,Alacant/Alicante,38.3,-0.4\n"
        ).encode("utf-8")
        with patch.object(updater, "http_get", return_value=csv_data), patch.object(
            updater,
            "load_center_overrides",
            return_value=[],
        ), patch.object(
            updater,
            "load_center_web_overrides",
            return_value={"03000001": "https://portal.edu.gva.es/03000001/"},
        ):
            centers, _ = updater.load_centers([])

        self.assertEqual(centers[0][9], "https://portal.edu.gva.es/03000001/")


class ResilientHttpTests(unittest.TestCase):
    def test_retries_after_two_minutes_and_allows_a_longer_attempt(self) -> None:
        clock = [0.0]
        attempts: list[float] = []
        sleeps: list[float] = []

        def monotonic() -> float:
            return clock[0]

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock[0] += seconds

        def request(_url: str, *, timeout_seconds: float) -> bytes:
            attempts.append(timeout_seconds)
            clock[0] += timeout_seconds
            if len(attempts) < 3:
                raise TimeoutError("timed out")
            return b"respuesta"

        result = updater.resilient_http_get(
            "https://example.test/adjudicaciones",
            retry_window_seconds=20,
            initial_timeout_seconds=2,
            retry_timeout_seconds=5,
            retry_delay_seconds=1,
            request_fn=request,
            sleep_fn=sleep,
            monotonic_fn=monotonic,
        )

        self.assertEqual(result, b"respuesta")
        self.assertEqual(attempts, [2, 5, 5])
        self.assertEqual(sleeps, [1, 1])

    def test_stops_when_the_total_retry_window_is_exhausted(self) -> None:
        clock = [0.0]
        attempts: list[float] = []

        def monotonic() -> float:
            return clock[0]

        def sleep(seconds: float) -> None:
            clock[0] += seconds

        def request(_url: str, *, timeout_seconds: float) -> bytes:
            attempts.append(timeout_seconds)
            clock[0] += timeout_seconds
            raise TimeoutError("timed out")

        with self.assertRaises(TimeoutError):
            updater.resilient_http_get(
                "https://example.test/adjudicaciones",
                retry_window_seconds=6,
                initial_timeout_seconds=2,
                retry_timeout_seconds=5,
                retry_delay_seconds=1,
                request_fn=request,
                sleep_fn=sleep,
                monotonic_fn=monotonic,
            )

        self.assertEqual(attempts, [2, 3])

    def test_does_not_retry_a_permanent_http_error(self) -> None:
        attempts = []

        def request(url: str, *, timeout_seconds: float) -> bytes:
            attempts.append(timeout_seconds)
            raise updater.urllib.error.HTTPError(url, 404, "Not Found", {}, None)

        with self.assertRaises(updater.urllib.error.HTTPError):
            updater.resilient_http_get(
                "https://example.test/no-existe",
                retry_window_seconds=20,
                request_fn=request,
                sleep_fn=lambda _seconds: self.fail("No debe esperar ante un error 404"),
            )

        self.assertEqual(len(attempts), 1)


class PeriodMetadataTests(unittest.TestCase):
    def test_start_year_is_derived_for_every_successive_year(self) -> None:
        cases = {
            "2025-2026": 2025,
            "2028-2029": 2028,
            "2999-3000": 2999,
            "3000-3001": 3000,
        }
        for school_year, expected in cases.items():
            with self.subTest(school_year=school_year):
                self.assertEqual(
                    updater.start_year_from_school_year(school_year),
                    expected,
                )

    def test_invalid_school_year_is_not_published(self) -> None:
        for value in (None, "", "2028", "2028-2030", "year-2028"):
            with self.subTest(value=value):
                self.assertIsNone(updater.start_year_from_school_year(value))

    def test_existing_json_gets_start_year_without_touching_rows(self) -> None:
        rows = [["03012736", "218", 526]]
        data = {
            "cuts": {
                "inicio": {
                    "school_year": "2028-2029",
                    "rows": rows,
                }
            }
        }
        self.assertTrue(updater.ensure_period_metadata(data))
        self.assertEqual(data["cuts"]["inicio"]["start_year"], 2028)
        self.assertIs(data["cuts"]["inicio"]["rows"], rows)
        self.assertFalse(updater.ensure_period_metadata(data))


class SecondaryHeaderSpecialtyTests(unittest.TestCase):
    def test_empty_legacy_dataset_is_upgraded_without_downloads(self) -> None:
        data = {
            "schema_version": updater.SCHEMA_VERSION,
            "cut_policy": {"version": 4},
            "cuts": {"inicio": {"rows": []}},
        }
        self.assertTrue(updater.migrate_secondary_header_policy(data, {}))
        self.assertEqual(data["schema_version"], updater.SCHEMA_VERSION)
        self.assertEqual(data["cut_policy"], updater.CUT_POLICY)

    def test_current_policy_does_not_migrate_again(self) -> None:
        data = {
            "schema_version": updater.SCHEMA_VERSION,
            "cut_policy": updater.CUT_POLICY,
        }
        self.assertFalse(updater.migrate_secondary_header_policy(data, {}))

    def test_legacy_migration_rebuilds_start_and_course(self) -> None:
        start_url = "https://example.test/start-sec.pdf"
        course_url = "https://example.test/course-sec.pdf"
        maestro_start = ["M1", "120", 10, "INFANTIL", "CEIP", "LLOC", "maestros", "", "inicio"]
        maestro_course = ["M2", "128", 20, "PRIMARIA", "CEIP", "LLOC", "maestros", "sub_determinada", "curso"]
        data = {
            "schema_version": 2,
            "cut_policy": {"version": 4},
            "cuts": {
                "inicio": {
                    "rows": [maestro_start, ["S1", "219", 999, "TECNOLOGIA", "IES", "LLOC", "secundaria", "", "inicio"]],
                    "pdfs": {"secundaria": {"url": start_url}},
                },
                "curso": {
                    "rows": [maestro_start, maestro_course],
                    "pdfs": [{"body": "secundaria", "url": course_url, "published_date": "2026-06-02"}],
                },
            },
            "processed_pdfs": {},
        }
        parsed_start = updater.ParsedPdf(
            start_url,
            "start-sha",
            "secundaria",
            "2025-07-30",
            [["S1", "219", 95, "TECNOLOGIA", "IES", "LLOC", "secundaria", "vacante"]],
        )
        parsed_course = updater.ParsedPdf(
            course_url,
            "course-sha",
            "secundaria",
            "2026-06-02",
            [["S2", "219", 40, "TECNOLOGIA", "IES", "LLOC", "secundaria", "sub_indeterminada"]],
        )
        with patch.object(updater, "http_get", return_value=b"pdf"), patch.object(
            updater,
            "parse_pdf",
            side_effect=[parsed_start, parsed_course],
        ):
            self.assertTrue(updater.migrate_secondary_header_policy(data, {}))

        self.assertEqual(data["schema_version"], updater.SCHEMA_VERSION)
        self.assertIn(maestro_start, [row[:9] for row in data["cuts"]["inicio"]["rows"]])
        self.assertIn(maestro_course, [row[:9] for row in data["cuts"]["curso"]["rows"]])
        start_rows = {updater.row_key(row): row for row in data["cuts"]["inicio"]["rows"]}
        course_rows = {updater.row_key(row): row for row in data["cuts"]["curso"]["rows"]}
        self.assertEqual(start_rows["S1|219|secundaria"][2], 95)
        self.assertEqual(course_rows["S2|219|secundaria"][2], 40)

    def test_pdfplumber_header_order(self) -> None:
        text = """Altres Cossos / Otros Cuerpos
PROFESSORS D'ENSENYAMENT SECUNDARI
219 TECNOLOGIA
95 GOMEZ NEBOT, HECTOR
"""
        self.assertEqual(updater.secondary_page_specialty(text), ("219", "TECNOLOGIA"))

    def test_pypdf_header_order(self) -> None:
        text = """Altres Cossos / Otros Cuerpos
PROFESSORS D'ENSENYAMENT SECUNDARI
TECNOLOGIA219
95
"""
        self.assertEqual(updater.secondary_page_specialty(text), ("219", "TECNOLOGIA"))

    def test_header_name_can_contain_comma(self) -> None:
        text = """Altres Cossos / Otros Cuerpos
PROFESSORS D'ENSENYAMENT SECUNDARI
2A5 MAQUINES, SERVEIS I PRODUCCIO
1 DOCENTE, PRUEBA
"""
        self.assertEqual(
            updater.secondary_page_specialty(text),
            ("2A5", "MAQUINES, SERVEIS I PRODUCCIO"),
        )

    def test_different_awarded_specialty_is_not_a_cut(self) -> None:
        block = [
            "912 ORTEGA FERNANDEZ, RUBEN Voluntaria",
            "918342 ALMASSORA(12000251)IES ALVARO FALOMIR",
            "206 / MATEMATIQUES",
            "Jornada completa VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "secundaria", ("219", "TECNOLOGIA"))
        self.assertIsNone(row)

    def test_classical_culture_uses_originating_pool_and_preserves_offered_code(self) -> None:
        text = "\n".join([
            "08/09/2026 Altres Cossos / Otros Cuerpos",
            "PROFESSORS D'ENSENYAMENT SECUNDARI",
            "202 GREC",
            *[f"{number} PRUEBA, DOCENTE {number}\nDesactivat" for number in range(1, 1001)],
            "1001 BENAVENT PLA, CAROLINA Voluntaria",
            "215753 MISLATA(46022889)IES MUSIC MARTIN I SOLER",
            "275 / CULTURA CLASSICA",
            "Jornada completa VACANT Adjudicat",
            "1002 BENAVENT PLA, CAROLINA Voluntaria",
            "215753 MISLATA(46022889)IES MUSIC MARTIN I SOLER",
            "275 / CULTURA CLASSICA",
            "Jornada completa VACANT No adjudicat",
        ])
        document = MagicMock()
        document.__enter__.return_value.pages = [MagicMock()]
        document.__enter__.return_value.pages[0].extract_text.return_value = text
        with patch.object(updater.pdfplumber, "open", return_value=document):
            result = updater.parse_pdf("https://example.test/260908_lis_sec.pdf", b"test", {})
        self.assertEqual(len(result.assignments), 1)
        self.assertEqual(result.assignments[0].specialty_code, "202")
        self.assertEqual(result.assignments[0].post_specialty_code, "275")
        self.assertEqual(result.rows[0][1:3], ["202", 1001])
        self.assertIn("Cultura Cl\u00e1sica", result.assignments[0].observations)
        self.assertEqual(len(result.covered_assignments), 1)
        self.assertEqual(result.covered_assignments[0].slot_id, "215753")
        self.assertEqual(result.covered_assignments[0].specialty_code, "275")

    def test_program_uses_unique_header_and_keeps_bilingual_note(self) -> None:
        block = [
            "257 MARTI NAVARRO, ANA MARIA Voluntaria",
            "871091 ALACANT(03001908)IES FIGUERAS PACHECO",
            "276 / AMBIT CIENTIFIC",
            "6 horas SUBSTITUCIO INDETERMINADA Adjudicat",
        ]
        covered = updater.parse_block(block, "secundaria", ("219", "TECNOLOGIA"), require_matching_specialty=False)
        status = updater.parse_status_block(block, "secundaria", ("219", "TECNOLOGIA"))
        results = updater.resolve_program_assignments([covered], [status], {"219": "TECNOLOGIA"})
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].specialty_code, "219")
        self.assertEqual(results[0].cut, 257)
        self.assertEqual(results[0].post_specialty_code, "276")
        self.assertEqual(results[0].observations, "276 \u00c1mbito Cient\u00edfico / \u00c0mbit Cient\u00edfic")
        self.assertEqual(covered.specialty_code, "276")
        other = updater.StatusRecord(286, status.candidate_name, "207", "A")
        with self.assertRaisesRegex(ValueError, "Ambiguous originating pool"):
            updater.resolve_program_assignments([covered], [status, other], {"219": "TECNOLOGIA", "207": "FISICA I QUIMICA"})

    def test_reviewed_programs_are_document_scoped_and_keep_verified_ranks(self) -> None:
        sha = "e77aaac6db8f3d271312a2a678af9e117655d28918692755bd897c38370463c3"
        reviews = updater.load_program_reviews(sha)
        self.assertEqual(len(reviews), 5)
        self.assertEqual(updater.load_program_reviews("another-document"), {})
        expected = {"883769": ("207", 19), "871064": ("207", 33),
                    "212420": ("203", 61), "905381": ("256", 276),
                    "832674": ("256", 94)}
        for slot, review in reviews.items():
            with self.subTest(slot=slot):
                code, rank = expected[slot]
                block = [f"999 {review['candidate_name']} Voluntaria",
                         f"{slot} LOCALIDAD({review['center_code']})IES PRUEBA",
                         f"{review['post_specialty_code']} / PROGRAMA",
                         "6 horas SUBSTITUCIO INDETERMINADA Adjudicat"]
                covered = updater.parse_block(block, "secundaria", ("219", "TECNOLOGIA"), require_matching_specialty=False)
                statuses = [updater.StatusRecord(rank, review['candidate_name'], code, "A"),
                            updater.StatusRecord(999, review['candidate_name'], "219", "A")]
                headers = {code: "ESPECIALIDAD REVISADA", "219": "TECNOLOGIA"}
                result = updater.resolve_program_assignments([covered], statuses, headers, reviews)
                self.assertEqual(len(result), 1)
                self.assertEqual((result[0].specialty_code, result[0].cut), (code, rank))
                self.assertEqual(result[0].observations, review['observations'])
                self.assertEqual(result[0].post_specialty_code, review['post_specialty_code'])
                with self.assertRaisesRegex(ValueError, "Ambiguous originating pool"):
                    updater.resolve_program_assignments([covered], statuses, headers)
                for field, value in (("candidate_name", "OTRA, PERSONA"), ("center_code", "99999999"), ("post_specialty_code", "999")):
                    bad = {slot: {**review, field: value}}
                    with self.assertRaisesRegex(ValueError, "identity does not match"):
                        updater.resolve_program_assignments([covered], statuses, headers, bad)
                with self.assertRaisesRegex(ValueError, "not uniquely awarded"):
                    updater.resolve_program_assignments([covered], statuses[1:], headers, reviews)
                with self.assertRaisesRegex(ValueError, "not uniquely awarded"):
                    updater.resolve_program_assignments([covered], statuses + [updater.StatusRecord(rank + 1, review['candidate_name'], code, "A")], headers, reviews)

    def test_duplicate_reviewed_program_slots_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            path.write_text(json.dumps({"documents": {"sha": {"assignments": [{"slot_id": "1"}, {"slot_id": "1"}]}}}), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "Duplicate reviewed"):
                updater.load_program_reviews("sha", path)

    def test_confirmed_program_decisions_reuse_current_ranks_not_old_positions(self) -> None:
        preferences = updater.load_confirmed_program_preferences("2026-10-06")
        decisions = updater.load_program_reviews("9c37583538315ed02524236e269ae69bdfa4649b5263b453d2ca63db13f80ee7")
        for slot, review in decisions.items():
            with self.subTest(slot=slot):
                name = review["candidate_name"]
                block = [f"999 {name} Voluntaria", f"{slot} LOCALIDAD({review['center_code']})IES PRUEBA",
                         f"{review['post_specialty_code']} / PROGRAMA", "6 horas SUBSTITUCIO INDETERMINADA Adjudicat"]
                post = updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False)
                code = review["specialty_code"]
                statuses = [updater.StatusRecord(22, name, code, "A"), updater.StatusRecord(77, name, "211", "A")]
                headers = {code: "BOLSA CONFIRMADA", "211": "ANGLES"}
                result = updater.resolve_program_assignments([post], statuses, headers, confirmed_preferences=preferences)
                self.assertEqual((result[0].specialty_code, result[0].cut), (code, 22))
                self.assertEqual(result[0].post_specialty_code, review["post_specialty_code"])
                self.assertEqual(result[0].observations, review["observations"])
                for field, value in (("candidate_name", "OTRA, PERSONA"), ("center_code", "99999999"), ("slot_id", "999999")):
                    other = updater.replace(post, **{field: value})
                    other_statuses = [updater.replace(status, candidate_name=other.candidate_name) for status in statuses]
                    with self.assertRaisesRegex(ValueError, "Ambiguous originating pool"):
                        updater.resolve_program_assignments([other], other_statuses, headers, confirmed_preferences=preferences)

    def test_program_preferences_require_owner_confirmation_same_year_and_no_conflict(self) -> None:
        entry = {"slot_id": "841479", "candidate_name": "VICEDO DURA, GUILLERMO",
                 "center_code": "03012980", "specialty_code": "256", "post_specialty_code": "297", "observations": "297 FPA"}
        doc = {"source_date": "2026-10-01", "reviewed_by": "project_owner", "assignments": [entry]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            def load(documents, date="2026-10-06"):
                path.write_text(json.dumps({"documents": documents}), encoding="utf8")
                return updater.load_confirmed_program_preferences(date, path)
            key = updater.program_preference_key(entry)
            self.assertIn(key, load({"old": doc}))
            self.assertEqual(load({"old": doc}, "2026-09-29"), {})
            self.assertEqual(load({"old": doc}, "2027-10-06"), {})
            self.assertEqual(load({"old": doc}, None), {})
            self.assertEqual(load({"old": {**doc, "reviewed_by": "unconfirmed"}}), {})
            self.assertEqual(load({"old": doc, "new": {**doc, "assignments": [{**entry, "specialty_code": "211"}]}}), {})
            self.assertEqual(key, updater.program_preference_key({**entry, "candidate_name": "Vicedo Dur\u00e1, Guillermo"}))

    def test_a_stale_program_preference_cannot_override_current_pdf_evidence(self) -> None:
        block = ["7 VICEDO DURA, GUILLERMO Voluntaria", "841479 NOVELDA(03012980)CENTRE FPA",
                 "297 / FPA COMUNICACIO", "6 horas SUBSTITUCIO DETERMINADA Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False)
        preferences = updater.load_confirmed_program_preferences("2026-10-06")
        status = updater.StatusRecord(7, post.candidate_name, "211", "A")
        result = updater.resolve_program_assignments([post], [status], {"211": "ANGLES"}, confirmed_preferences=preferences)
        self.assertEqual((result[0].specialty_code, result[0].cut), ("211", 7))
        with self.assertRaisesRegex(ValueError, "Ambiguous originating pool"):
            updater.resolve_program_assignments([post], [status, updater.StatusRecord(8, post.candidate_name, "204", "A")],
                                                {"211": "ANGLES", "204": "CASTELLANO"}, confirmed_preferences=preferences)

    def test_ambiguous_programs_produce_a_structured_report_without_guessing(self) -> None:
        block = ["7 VICEDO DURA, GUILLERMO Voluntaria", "841479 NOVELDA(03012980)CENTRE FPA",
                 "297 / FPA COMUNICACIO", "6 horas SUBSTITUCIO DETERMINADA Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False)
        statuses = [updater.StatusRecord(rank, post.candidate_name, code, "A") for code, rank in (("211", 7), ("256", 230))]
        with self.assertRaises(updater.ProgramReviewRequired) as caught:
            updater.resolve_program_assignments([post], statuses, {"211": "ANGLES", "256": "VALENCIA"})
        cases = caught.exception.cases
        self.assertEqual(cases[0]["slot_id"], "841479")
        self.assertEqual(cases[0]["candidate_pools"], [{"specialty_code": "211", "position": 7}, {"specialty_code": "256", "position": 230}])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pending.json"
            with patch.dict(updater.os.environ, {"GITHUB_RUN_ID": "17", "GITHUB_RUN_ATTEMPT": "2"}):
                updater.save_program_review_report(cases, path)
            report = json.loads(path.read_text(encoding="utf8"))
            self.assertEqual(report["run_id"], "17")
            self.assertEqual(report["run_attempt"], "2")
            self.assertEqual(report["cases"], cases)

    def test_fpa_294_uses_unique_pool_and_preserves_placement_details(self) -> None:
        block = ["122 PIERA VIVAS, MARIA DOLORES Voluntaria",
                 "767286 PICASSENT(46023951)CENTRE PUBLIC FPA PRESENTACION SAEZ",
                 "294 / FPA COMUNICACIO (ANGLES)",
                 "Jornada completa / ING. SUBSTITUCIO DETERMINADA Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False)
        status = updater.parse_status_block(block, "secundaria", ("211", "ANGLES"))
        resolved = updater.resolve_program_assignments([post], [status], {"211": "ANGLES"})
        self.assertEqual(len(resolved), 1)
        self.assertEqual((resolved[0].specialty_code, resolved[0].cut, resolved[0].post_specialty_code), ("211", 122, "294"))
        self.assertEqual((resolved[0].placement_type, resolved[0].workload), ("sub_determinada", "C"))
        self.assertTrue(resolved[0].english_requirement)
        self.assertIn("294 FPA", resolved[0].observations)

    def test_fpa_294_requires_review_when_two_pools_are_awarded(self) -> None:
        block = ["174 SODRIC GOLMAYO, ISABEL Voluntaria",
                 "600296 ALACANT(03012888)CENTRE PUBLIC FPA F. GINER DE LOS RIOS",
                 "294 / FPA COMUNICACIO (ANGLES)", "Jornada completa / ING. VACANT Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False)
        statuses = [updater.StatusRecord(rank, post.candidate_name, code, "A") for code, rank in (("204", 161), ("211", 174))]
        headers = {"204": "CASTELLANO", "211": "ANGLES"}
        with self.assertRaises(updater.ProgramReviewRequired) as caught:
            updater.resolve_program_assignments([post], statuses, headers)
        self.assertEqual(caught.exception.cases[0]["slot_id"], "600296")
        self.assertEqual(len(caught.exception.cases[0]["candidate_pools"]), 2)
        for code, rank in (("204", 161), ("211", 174)):
            review = {"600296": {"slot_id": "600296", "candidate_name": post.candidate_name,
                      "center_code": "03012888", "specialty_code": code,
                      "post_specialty_code": "294", "observations": "294 FPA"}}
            result = updater.resolve_program_assignments([post], statuses, headers, review)
            self.assertEqual((result[0].specialty_code, result[0].cut), (code, rank))
            self.assertEqual(result[0].placement_type, "vacante")

    def test_fpa_295_uses_unique_english_pool_and_keeps_its_requirement(self) -> None:
        block = ["57 HERNANDEZ BERTO, ANA Voluntaria",
                 "769157 ALACANT(03012891)CENTRE PUBLIC FPA PROFESOR ALBERTO BARRIOS",
                 "295 / FPA COMUNICACIO (VALENCIA/ANGLES)",
                 "Jornada completa / ING. SUBSTITUCIO INDETERMINADA Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False)
        status = updater.parse_status_block(block, "secundaria", ("211", "ANGLES"))
        resolved = updater.resolve_program_assignments([post], [status], {"211": "ANGLES"})
        self.assertEqual(len(resolved), 1)
        self.assertEqual((resolved[0].specialty_code, resolved[0].cut, resolved[0].post_specialty_code), ("211", 57, "295"))
        self.assertTrue(resolved[0].english_requirement)
        self.assertIn("295", resolved[0].observations)

    def test_fpa_292_keeps_unique_biology_pool_and_rejects_ambiguity(self) -> None:
        block = ["58 SIMO VEDRENO, RICARDO Voluntaria",
                 "767329 MISLATA(46017651)CENTRE PUBLIC FPA",
                 "292 / FPA CIENTIFIC/TECNOLOGIC",
                 "Jornada completa SUBSTITUCIO INDETERMINADA Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("208", "BIOLOGIA I GEOLOGIA"), require_matching_specialty=False)
        status = updater.parse_status_block(block, "secundaria", ("208", "BIOLOGIA I GEOLOGIA"))
        headers = {"208": "BIOLOGIA I GEOLOGIA", "219": "TECNOLOGIA"}
        result = updater.resolve_program_assignments([post], [status], headers)
        self.assertEqual((result[0].specialty_code, result[0].cut, result[0].post_specialty_code), ("208", 58, "292"))
        self.assertEqual(result[0].workload, "C")
        self.assertEqual(result[0].placement_type, "sub_indeterminada")
        self.assertIn("292 FPA", result[0].observations)
        with self.assertRaisesRegex(ValueError, "Ambiguous originating pool"):
            updater.resolve_program_assignments([post], [status, updater.StatusRecord(10, status.candidate_name, "219", "A")], headers)

    def test_september_29_owner_choice_uses_physics_rank(self) -> None:
        reviews = updater.load_program_reviews("9e8bacd93c1d02f8918f872dddd673db23dada3db9f3f5e66b8ec79e868de741")
        self.assertEqual(set(reviews), {"875872"})
        block = ["8 BAGAN SEVILLANO, CARLOS Voluntaria", "875872 CASTELLO(12005738)IES LA PLANA",
                 "276 / AMBIT CIENTIFIC", "6 horas SUBSTITUCIO INDETERMINADA Adjudicat"]
        post = updater.parse_block(block, "secundaria", ("219", "TECNOLOGIA"), require_matching_specialty=False)
        statuses = [updater.StatusRecord(rank, post.candidate_name, code, "A") for code, rank in (("206", 127), ("207", 67), ("219", 8))]
        result = updater.resolve_program_assignments([post], statuses, {"206": "MATEMATIQUES", "207": "FISICA I QUIMICA", "219": "TECNOLOGIA"}, reviews)
        self.assertEqual((result[0].specialty_code, result[0].cut, result[0].post_specialty_code), ("207", 67, "276"))
        self.assertEqual(result[0].workload, 6)
        self.assertEqual(result[0].observations, reviews["875872"]["observations"])

    def test_unknown_cross_specialty_code_is_not_a_program_exception(self) -> None:
        block = [
            "1940 CANOS CABEDO, MARIA DE LA PURIFICACION Voluntaria",
            "875307 BORRIANA(12000704)IES JAUME I",
            "205 / GEOGRAFIA I HISTORIA",
            "Jornada completa VACANT Adjudicat",
        ]
        covered = updater.parse_block(block, "secundaria", ("206", "MATEMATIQUES"), require_matching_specialty=False)
        status = updater.parse_status_block(block, "secundaria", ("206", "MATEMATIQUES"))
        self.assertEqual(updater.resolve_program_assignments([covered], [status], {"206": "MATEMATIQUES"}), [])

    def test_canos_is_geography_but_not_mathematics(self) -> None:
        block = [
            "1940 CANOS CABEDO, MARIA DE LA PURIFICACION Voluntaria",
            "875307 BORRIANA(12000704)IES JAUME I",
            "205 / GEOGRAFIA I HISTORIA",
            "Jornada completa VACANT Adjudicat",
        ]
        self.assertIsNone(
            updater.parse_block(block, "secundaria", ("206", "MATEMATIQUES"))
        )

        geography = updater.parse_block(
            [
                "230 CANOS CABEDO, MARIA DE LA PURIFICACION Voluntaria",
                "875307 BORRIANA(12000704)IES JAUME I",
                "205 / GEOGRAFIA I HISTORIA",
                "Jornada completa VACANT Adjudicat",
            ],
            "secundaria",
            ("205", "GEOGRAFIA I HISTORIA"),
        )
        self.assertIsNotNone(geography)
        self.assertEqual(geography.cut, 230)
        self.assertEqual(geography.specialty_code, "205")

    def test_matching_header_and_position_specialty_is_canonical(self) -> None:
        block = [
            "95 GOMEZ NEBOT, HECTOR Peticion: 1 Voluntaria",
            "921979 ALMASSORA(12000251)IES ALVARO FALOMIR",
            "219 / TECNOLOGIA",
            "Jornada completa VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "secundaria", ("219", "TECNOLOGIA"))
        self.assertIsNotNone(row)
        self.assertEqual(row.cut, 95)
        self.assertEqual(row.center_code, "12000251")
        self.assertEqual(row.specialty_code, "219")
        self.assertEqual(row.specialty_name, "TECNOLOGIA")
        self.assertEqual(row.candidate_name, "GOMEZ NEBOT, HECTOR")
        self.assertEqual(row.workload, "C")
        self.assertFalse(row.itinerant)
        self.assertEqual(row.slot_id, "921979")

    def test_workload_and_itinerancy_are_read_from_the_awarded_block(self) -> None:
        block = [
            "72 RODENAS BRAVO, ELENA Peticion: 1 Voluntaria",
            "920377 VILLENA(03009154)CEIP SANTA TERESA",
            "128 / EDUCACIO PRIMARIA",
            "23 horas Itinerante VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "maestros")

        self.assertIsNotNone(row)
        self.assertEqual(row.workload, 23)
        self.assertTrue(row.itinerant)
        self.assertEqual(row.slot_id, "920377")

    def test_decimal_workloads_with_and_without_english_requirement(self) -> None:
        for label, hours in (("/ ING.11,5 horas", 11.5), ("7,67 hores", 7.67), ("11.5 horas", 11.5)):
            with self.subTest(label=label):
                row = updater.parse_block([
                    "553 DOCENTE, PRUEBA",
                    "900001 ASPE(03002743)CEIP LA SERRANICA",
                    "128 / EDUCACIO PRIMARIA",
                    f"{label} VACANT Adjudicat",
                ], "maestros")
                self.assertIsNotNone(row)
                self.assertEqual(row.workload, hours)
                self.assertEqual(row.english_requirement, "ING" in label)

    def test_maestros_keeps_assignment_specialty(self) -> None:
        block = [
            "553 DOCENTE, PRUEBA",
            "900001 ASPE(03002743)CEIP LA SERRANICA",
            "128 / EDUCACIO PRIMARIA",
            "VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "maestros")
        self.assertIsNotNone(row)
        self.assertEqual(row.specialty_code, "128")

    def test_maestros_detects_english_requirement_in_same_block(self) -> None:
        block = [
            "7212 FERRER MARGAIX, SUSANA",
            "900001 TORREVIEJA(03022092)CEIP NUMERO 16",
            "128 / EDUCACIO PRIMARIA",
            "/ ING.23 horas VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "maestros")
        self.assertIsNotNone(row)
        self.assertTrue(row.english_requirement)
        self.assertEqual(row.candidate_name, "FERRER MARGAIX, SUSANA")
        self.assertEqual(row.workload, 23)

    def test_maestros_without_ing_is_not_marked(self) -> None:
        block = [
            "5155 SENENT SOLER, SAUL",
            "900001 VALENCIA(46000001)CENTRE PUBLIC FPA",
            "153 / FPA PRIMARIA",
            "23 horas VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "maestros")
        self.assertIsNotNone(row)
        self.assertFalse(row.english_requirement)

    def test_secondary_detects_english_requirement_in_same_block(self) -> None:
        block = [
            "95 DOCENTE, PRUEBA",
            "900001 ALMASSORA(12000251)IES ALVARO FALOMIR",
            "219 / TECNOLOGIA",
            "/ ING.Jornada completa VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "secundaria", ("219", "TECNOLOGIA"))
        self.assertIsNotNone(row)
        self.assertTrue(row.english_requirement)

    def test_secondary_without_ing_is_not_marked(self) -> None:
        block = [
            "23 MESEGUER LLOPIS, LUIS SALVADOR",
            "904138 ENGUERA(46020297)IES DE ENGUERA",
            "3A1 / CUINA I PASTISSERIA",
            "Jornada completa VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "secundaria", ("3A1", "CUINA I PASTISSERIA"))
        self.assertIsNotNone(row)
        self.assertFalse(row.english_requirement)

    def test_other_language_marker_is_not_published_as_an_observation(self) -> None:
        block = [
            "23 DOCENTE, PRUEBA",
            "900001 ALMASSORA(12000251)IES ALVARO FALOMIR",
            "211 / ANGLES",
            "/ FRA. Jornada completa VACANT Adjudicat",
        ]
        row = updater.parse_block(block, "secundaria", ("211", "ANGLES"))

        self.assertIsNotNone(row)
        self.assertEqual(row.observations, "")

    def test_status_block_keeps_the_current_rank_and_pool_specialty(self) -> None:
        record = updater.parse_status_block(
            ["23 DOCENTE, PRUEBA", "Ha participat"],
            "secundaria",
            ("3A1", "CUINA I PASTISSERIA"),
        )

        self.assertIsNotNone(record)
        self.assertEqual(record.position, 23)
        self.assertEqual(record.candidate_name, "DOCENTE, PRUEBA")
        self.assertEqual(record.specialty_code, "3A1")
        self.assertEqual(record.status, "P")


class VacancyTotalsTests(unittest.TestCase):
    @staticmethod
    def assignment(code: str, placement_type: str, body: str, cut: int = 1) -> updater.Adjudication:
        return updater.Adjudication(
            cut=cut,
            candidate_name=f"DOCENTE {body} {code} {cut}",
            center_code=f"C{cut}",
            specialty_code=code,
            specialty_name=f"ESPECIALIDAD {code}",
            center_name="CENTRO",
            locality="LOCALIDAD",
            body=body,
            placement_type=placement_type,
            english_requirement=False,
            workload=12,
            itinerant=True,
        )
    @classmethod
    def parsed(
        cls,
        url: str,
        sha: str,
        body: str,
        date: str,
        assignments: list[updater.Adjudication],
    ) -> updater.ParsedPdf:
        return updater.ParsedPdf(url, sha, body, date, [], assignments)

    def test_inicio_counts_only_vacancies_owned_by_each_body(self) -> None:
        data = json.loads(json.dumps(updater.DEFAULT_DATA))
        masters = self.parsed(
            "https://example.test/inicio-maestros.pdf",
            "sha-maestros",
            "maestros",
            "2026-07-15",
            [
                self.assignment("128", "vacante", "maestros", 1),
                self.assignment("128", "sub_indeterminada", "maestros", 2),
                self.assignment("205", "vacante", "maestros", 3),
            ],
        )
        secondary = self.parsed(
            "https://example.test/inicio-secundaria.pdf",
            "sha-secundaria",
            "secundaria",
            "2026-07-15",
            [
                self.assignment("206", "vacante", "secundaria", 1),
                self.assignment("206", "sub_determinada", "secundaria", 2),
                self.assignment("128", "vacante", "secundaria", 3),
            ],
        )

        self.assertTrue(updater.apply_vacancy_totals_inicio(data, [masters, secondary]))
        summary = data["vacancy_totals"]["inicio"]
        self.assertEqual(summary["school_year"], "2026-2027")
        self.assertEqual(summary["start_year"], 2026)
        self.assertEqual(summary["counts"], {"128": 1, "206": 1})
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["bodies"]["maestros"]["pdf_vacancy_total"], 2)
        self.assertEqual(summary["bodies"]["maestros"]["excluded_other_body_vacancies"], 1)
        self.assertEqual(summary["bodies"]["secundaria"]["excluded_other_body_vacancies"], 1)
        self.assertIsNone(data["vacancy_totals"]["curso"])

    def test_inicio_correction_replaces_one_body_and_new_course_resets(self) -> None:
        data = json.loads(json.dumps(updater.DEFAULT_DATA))
        first_master = self.parsed(
            "https://example.test/master.pdf",
            "master-1",
            "maestros",
            "2026-07-15",
            [self.assignment("128", "vacante", "maestros", 1)],
        )
        secondary = self.parsed(
            "https://example.test/secondary.pdf",
            "secondary-1",
            "secundaria",
            "2026-07-15",
            [self.assignment("206", "vacante", "secundaria", 1)],
        )
        updater.apply_vacancy_totals_inicio(data, [first_master, secondary])

        corrected_master = self.parsed(
            "https://example.test/master-corrected.pdf",
            "master-2",
            "maestros",
            "2026-07-16",
            [
                self.assignment("128", "vacante", "maestros", 1),
                self.assignment("128", "vacante", "maestros", 2),
            ],
        )
        updater.apply_vacancy_totals_inicio(data, [corrected_master])
        self.assertEqual(data["vacancy_totals"]["inicio"]["counts"], {"128": 2, "206": 1})

        next_course = self.parsed(
            "https://example.test/master-2027.pdf",
            "master-2027",
            "maestros",
            "2027-07-15",
            [self.assignment("128", "vacante", "maestros", 1)],
        )
        updater.apply_vacancy_totals_inicio(data, [next_course])
        self.assertEqual(data["vacancy_totals"]["inicio"]["school_year"], "2027-2028")
        self.assertEqual(data["vacancy_totals"]["inicio"]["counts"], {"128": 1})
        self.assertIsNone(data["vacancy_totals"]["curso"])

    def test_curso_accumulates_documents_and_replaces_a_corrected_url(self) -> None:
        data = json.loads(json.dumps(updater.DEFAULT_DATA))
        first = self.parsed(
            "https://example.test/curso-maestros.pdf",
            "curso-master-1",
            "maestros",
            "2026-09-08",
            [
                self.assignment("128", "vacante", "maestros", 1),
                self.assignment("128", "sub_indeterminada", "maestros", 2),
            ],
        )
        secondary = self.parsed(
            "https://example.test/curso-secundaria.pdf",
            "curso-secondary-1",
            "secundaria",
            "2026-09-08",
            [self.assignment("206", "vacante", "secundaria", 1)],
        )
        self.assertTrue(updater.apply_vacancy_totals_curso(data, [first, secondary]))
        summary = data["vacancy_totals"]["curso"]
        self.assertEqual(summary["first_date"], "2026-09-08")
        self.assertEqual(summary["counts"], {"128": 1, "206": 1})
        self.assertEqual(summary["total"], 2)
        self.assertFalse(updater.apply_vacancy_totals_curso(data, [first, secondary]))

        corrected = self.parsed(
            "https://example.test/curso-maestros.pdf",
            "curso-master-2",
            "maestros",
            "2026-09-08",
            [
                self.assignment("128", "vacante", "maestros", 1),
                self.assignment("128", "vacante", "maestros", 2),
            ],
        )
        later = self.parsed(
            "https://example.test/curso-maestros-2.pdf",
            "curso-master-3",
            "maestros",
            "2026-09-10",
            [self.assignment("123", "vacante", "maestros", 1)],
        )
        self.assertTrue(updater.apply_vacancy_totals_curso(data, [corrected, later]))
        summary = data["vacancy_totals"]["curso"]
        self.assertEqual(summary["first_date"], "2026-09-08")
        self.assertEqual(summary["updated_at"], "2026-09-10")
        self.assertEqual(summary["counts"], {"123": 1, "128": 2, "206": 1})
        self.assertEqual(summary["total"], 4)


class StartFallbackTests(unittest.TestCase):
    def test_refreshes_start_fallback_without_replacing_course_cut(self) -> None:
        secondary_start = [
            "46020297", "3A1", 23, "CUINA", "IES", "ENGUERA",
            "secundaria", "vacante", "inicio", True, False, None,
        ]
        secondary_course = [
            "03000001", "3A1", 30, "CUINA", "IES", "ALACANT",
            "secundaria", "sub_indeterminada", "curso", False, False, None,
        ]
        stale_start = list(secondary_start)
        stale_start[9] = False
        data = {
            "cuts": {
                "inicio": {"school_year": "2026-2027", "rows": [secondary_start]},
                "curso": {
                    "school_year": "2026-2027",
                    "rows": [stale_start, secondary_course],
                },
            }
        }

        self.assertTrue(updater.sync_start_fallback_rows(data, "secundaria"))
        rows = {updater.row_key(row): row for row in data["cuts"]["curso"]["rows"]}
        self.assertTrue(rows["46020297|3A1|secundaria"][9])
        self.assertEqual(rows["03000001|3A1|secundaria"][8], "curso")

    def test_first_current_course_pdf_drops_previous_course_overrides(self) -> None:
        start_one = [
            "03000001", "128", 100, "PRIMARIA", "CEIP UNO", "ALACANT",
            "maestros", "vacante", "inicio", False, False, 80,
        ]
        start_two = [
            "03000002", "128", 200, "PRIMARIA", "CEIP DOS", "ELX",
            "maestros", "vacante", "inicio", False, False, 160,
        ]
        previous_course = [
            "03000002", "128", 250, "PRIMARIA", "CEIP DOS", "ELX",
            "maestros", "sub_indeterminada", "curso", False, False, None,
        ]
        previous_only = [
            "03000003", "128", 300, "PRIMARIA", "CEIP TRES", "ALCOI",
            "maestros", "sub_determinada", "curso", False, False, None,
        ]
        current = [
            "03000004", "128", 350, "PRIMARIA", "CEIP CUATRO", "DENIA",
            "maestros", "vacante", False, False, 280,
        ]
        data = {
            "cuts": {
                "inicio": {
                    "school_year": "2026-2027",
                    "updated_at": "2026-07-15",
                    "rows": [start_one, start_two],
                },
                "curso": {
                    "school_year": "2026-2027",
                    "updated_at": "2026-06-02",
                    "rows": [start_one, previous_course, previous_only],
                    "pdfs": [{"published_date": "2026-06-02", "body": "maestros"}],
                },
            },
            "processed_pdfs": {},
        }
        parsed = updater.ParsedPdf(
            "https://example.test/260903_lis_mae.pdf",
            "sha-current",
            "maestros",
            "2026-09-03",
            [current],
            [],
        )

        self.assertTrue(updater.apply_curso(data, [parsed]))

        rows = {updater.row_key(row): row for row in data["cuts"]["curso"]["rows"]}
        self.assertEqual(set(rows), {
            "03000001|128|maestros",
            "03000002|128|maestros",
            "03000004|128|maestros",
        })
        self.assertEqual(rows["03000002|128|maestros"][8], "inicio")
        self.assertEqual(rows["03000004|128|maestros"][8], "curso")
        self.assertEqual(data["cuts"]["curso"]["updated_at"], "2026-09-03")
        self.assertEqual(len(data["cuts"]["curso"]["pdfs"]), 1)


class CutSchemaTests(unittest.TestCase):
    def test_legacy_stored_row_is_extended_without_changing_old_fields(self) -> None:
        old = ["M1", "128", 10, "PRIMARIA", "CEIP", "LLOC", "maestros", "vacante", "inicio"]
        new = updater.row_with_origin(old, "inicio")

        self.assertEqual(new[:9], old)
        self.assertEqual(new[9], False)
        self.assertEqual(new[10], False)
        self.assertIsNone(new[11])
        self.assertEqual(len(new), 12)

    def test_new_parsed_row_keeps_true_flag_after_origin_is_added(self) -> None:
        parsed = ["M1", "128", 10, "PRIMARIA", "CEIP", "LLOC", "maestros", "vacante", True]
        stored = updater.row_with_origin(parsed, "curso")

        self.assertEqual(stored[:8], parsed[:8])
        self.assertEqual(stored[8:], ["curso", True, False, None])

    def test_new_parsed_row_keeps_english_and_itinerant_flags_independently(self) -> None:
        parsed = ["M1", "128", 10, "PRIMARIA", "CEIP", "LLOC", "maestros", "vacante", True, False]
        stored = updater.row_with_origin(parsed, "inicio")

        self.assertEqual(stored[8:], ["inicio", True, False, None])

        parsed[8:] = [False, True]
        stored = updater.row_with_origin(parsed, "curso")
        self.assertEqual(stored[8:], ["curso", False, True, None])

    def test_new_parsed_row_keeps_master_specialty_position(self) -> None:
        parsed = ["M1", "126", 4951, "AL", "CEIP", "LLOC", "maestros", "vacante", False, False, 489]
        stored = updater.row_with_origin(parsed, "inicio")

        self.assertEqual(stored[8:], ["inicio", False, False, 489])

    def test_schema_upgrade_is_idempotent(self) -> None:
        legacy = ["M1", "128", 10, "PRIMARIA", "CEIP", "LLOC", "maestros", "vacante", "inicio"]
        data = {
            "schema_version": 3,
            "cut_format": updater.CUT_FORMAT[:-1],
            "cuts": {"inicio": {"rows": [legacy]}, "curso": {"rows": []}},
        }

        self.assertTrue(updater.ensure_cut_schema(data))
        self.assertEqual(data["schema_version"], updater.SCHEMA_VERSION)
        self.assertEqual(
            data["cut_format"][-3:],
            ["requisitoIngles", "itinerante", "posicionEspecialidad"],
        )
        self.assertEqual(data["cuts"]["inicio"]["rows"][0][9], False)
        self.assertEqual(data["cuts"]["inicio"]["rows"][0][10], False)
        self.assertIsNone(data["cuts"]["inicio"]["rows"][0][11])
        self.assertFalse(updater.ensure_cut_schema(data))


class MasterCutPositionTests(unittest.TestCase):
    def positions_file(self, directory: Path) -> Path:
        path = directory / "posiciones_bolsa.json"
        payload = {
            "schema_version": 9,
            "academic_year": "2026/2027",
            "person_fields": [
                "display_name",
                "official_name",
                "positions",
                "source",
                "master_general_positions",
                "gender",
            ],
            "master_general_position_fields": [
                "position_at_course_start",
                "position_after_adjudication",
            ],
            "position_fields": [
                "specialty_code",
                "position_at_course_start",
                "position_without_deactivated",
                "position_after_adjudication",
            ],
            "people": [
                [
                    "Teresa Mercedes Adsuar Mas",
                    "ADSUAR MAS, TERESA MERCEDES",
                    [["126", 495, 410, 489]],
                    "maestros",
                    [4998, 4951],
                    "f",
                ],
                [
                    "Persona FPA AL",
                    "PERSONA, FPA AL",
                    [["126", 12, 4, 12]],
                    "mixto",
                    [101, 101],
                    "f",
                ],
            ],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_index_resolves_master_position_and_fpa_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            index = updater.MasterCutPositionIndex(self.positions_file(Path(tmp)))

        self.assertEqual(index.academic_year, "2026-2027")
        self.assertEqual(index.resolve(4951, "126", "2026-2027"), 489)
        self.assertEqual(index.resolve(101, "151", "2026-2027"), 12)
        self.assertIsNone(index.resolve(4951, "126", "2025-2026"))
        self.assertIsNone(index.resolve(4951, "206", "2026-2027"))

    def test_continuous_snapshot_resolves_duplicate_general_rank_by_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self.positions_file(Path(tmp))
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["reference_stage"] = "adjudicacion_continua"
            payload["position_reference"] = {
                "kind": "adjudicacion_continua",
                "academic_year": "2026/2027",
                "date": "2026-09-03",
            }
            payload["people"].append([
                "Aina Jorda Blasco",
                "JORDA BLASCO, AINA",
                [["126", 2686, 2345, 1397]],
                "maestros",
                [10167, 4951],
                "f",
            ])
            path.write_text(json.dumps(payload), encoding="utf-8")

            index = updater.MasterCutPositionIndex(path)

        self.assertIn((4951, "126"), index.ambiguous_general_specialties)
        self.assertIsNone(index.resolve(4951, "126", "2026-2027"))
        self.assertEqual(
            index.resolve(
                4951,
                "126",
                "2026-2027",
                "ADSUAR MAS, TERESA MERCEDES",
            ),
            489,
        )
        self.assertEqual(
            index.resolve(4951, "126", "2026-2027", "JORDA BLASCO, AINA"),
            1397,
        )

    def test_existing_cut_position_survives_a_mixed_continuous_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self.positions_file(Path(tmp))
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["reference_stage"] = "adjudicacion_continua"
            payload["people"].append([
                "Aina Jorda Blasco",
                "JORDA BLASCO, AINA",
                [["126", 2686, 2345, 1397]],
                "maestros",
                [10167, 4951],
                "f",
            ])
            path.write_text(json.dumps(payload), encoding="utf-8")
            index = updater.MasterCutPositionIndex(path)

        stored = [
            "03004715", "126", 4951, "AL", "CEIP", "ELX", "maestros",
            "vacante", "inicio", False, False, 489,
        ]
        data = {
            "cuts": {
                "inicio": {"school_year": "2026-2027", "rows": [stored]},
                "curso": {"school_year": "2026-2027", "rows": [stored], "pdfs": []},
            }
        }

        updater.enrich_master_cut_positions(data, index)

        self.assertEqual(data["cuts"]["inicio"]["rows"][0][11], 489)
        self.assertEqual(data["cuts"]["curso"]["rows"][0][11], 489)

    def test_enrichment_applies_only_to_current_master_start_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            index = updater.MasterCutPositionIndex(self.positions_file(Path(tmp)))
        start_master = ["03004715", "126", 4951, "AL", "CEIP", "ELX", "maestros", "vacante", "inicio", False, False]
        start_secondary = ["03000000", "206", 10, "MAT", "IES", "ELX", "secundaria", "vacante", "inicio", False, False]
        old_course = ["03011111", "126", 4951, "AL", "CEIP", "ELX", "maestros", "sub_indeterminada", "curso", False, False]
        data = {
            "cuts": {
                "inicio": {
                    "school_year": "2026-2027",
                    "rows": [start_master, start_secondary],
                },
                "curso": {
                    "school_year": "2026-2027",
                    "rows": [start_master, old_course, start_secondary],
                },
            }
        }

        self.assertTrue(updater.ensure_cut_schema(data))
        self.assertTrue(updater.enrich_master_cut_positions(data, index))
        start_rows = {updater.row_key(row): row for row in data["cuts"]["inicio"]["rows"]}
        course_rows = {
            (updater.row_key(row), updater.row_origin(row, "inicio")): row
            for row in data["cuts"]["curso"]["rows"]
        }
        self.assertEqual(start_rows["03004715|126|maestros"][11], 489)
        self.assertIsNone(start_rows["03000000|206|secundaria"][11])
        self.assertEqual(course_rows[("03004715|126|maestros", "inicio")][11], 489)
        self.assertIsNone(course_rows[("03011111|126|maestros", "curso")][11])


class DuplicatePdfTests(unittest.TestCase):
    def test_known_sha_is_registered_without_parsing_the_pdf_again(self) -> None:
        content = b"same-pdf"
        sha256 = updater.hashlib.sha256(content).hexdigest()
        original_url = "https://example.test/manual#260903_lis_mae.pdf"
        official_url = "https://example.test/260903_lis_mae.pdf"
        data = json.loads(json.dumps(updater.DEFAULT_DATA))
        data["processed_pdfs"] = {
            original_url: {
                "sha256": sha256,
                "mode": "curso",
                "body": "maestros",
                "published_date": "2026-09-03",
                "rows": 1226,
            }
        }

        with patch.object(
            updater,
            "extract_pdf_links",
            return_value=[{"url": official_url, "text": "Listado 03/09/2026"}],
        ), patch.object(updater, "http_get", return_value=content), patch.object(
            updater, "parse_pdf"
        ) as parse_pdf:
            changed = updater.run_mode(
                data,
                "curso",
                {},
                "2026-2027",
            )

        self.assertTrue(changed)
        parse_pdf.assert_not_called()
        self.assertEqual(data["processed_pdfs"][official_url]["duplicate_of"], original_url)
        self.assertEqual(data["processed_pdfs"][official_url]["body"], "maestros")


class IncompletePublicationTests(unittest.TestCase):
    def test_failed_program_review_is_reported_before_any_publication(self) -> None:
        case = {"slot_id": "841479", "candidate_name": "VICEDO DURA, GUILLERMO",
                "center_code": "03012980", "post_specialty_code": "297",
                "candidate_pools": [{"specialty_code": "211", "position": 7},
                                    {"specialty_code": "256", "position": 230}]}
        url = "https://example.test/261001_lis_sec.pdf"
        content = b"pdf"
        data = json.loads(json.dumps(updater.DEFAULT_DATA))
        before = json.loads(json.dumps(data))
        context = MagicMock()
        with patch.object(updater, "extract_pdf_links", return_value=[{"url": url, "text": "Secundaria"}]), \
             patch.object(updater, "http_get", return_value=content), \
             patch.object(updater, "parse_pdf", side_effect=updater.ProgramReviewRequired([case])), \
             patch.object(updater, "save_program_review_report") as report, \
             patch.object(updater, "apply_curso") as apply_course, \
             patch.object(updater, "reconcile_after_adjudication") as reconcile:
            with self.assertRaisesRegex(RuntimeError, "Actualizacion incompleta"):
                updater.run_mode(data, "curso", {}, "2026-2027", context)
        report.assert_called_once_with([{**case, "source_url": url,
                                        "pdf_sha256": updater.hashlib.sha256(content).hexdigest()}])
        self.assertEqual(data, before)
        apply_course.assert_not_called()
        context.apply.assert_not_called()
        reconcile.assert_not_called()

    def test_failed_pdf_prevents_partial_results_profiles_and_offer_removal(self) -> None:
        for mode in ("inicio", "curso"):
            for failure in (ValueError("Ambiguous originating pool"), TimeoutError("sin respuesta")):
                with self.subTest(mode=mode, failure=type(failure).__name__):
                    data = json.loads(json.dumps(updater.DEFAULT_DATA))
                    before = json.loads(json.dumps(data))
                    context = MagicMock()
                    valid = updater.ParsedPdf("https://example.test/260922_lis_mae.pdf", "mae-sha",
                                              "maestros", "2026-09-22", [], [], [], [])
                    links = [{"url": valid.url, "text": "Maestros 22/09/2026"},
                             {"url": "https://example.test/260922_lis_sec.pdf", "text": "Secundaria 22/09/2026"}]
                    with patch.object(updater, "extract_pdf_links", return_value=links), \
                         patch.object(updater, "http_get", return_value=b"pdf"), \
                         patch.object(updater, "parse_pdf", side_effect=[valid, failure]), \
                         patch.object(updater, "apply_inicio") as apply_start, \
                         patch.object(updater, "apply_curso") as apply_course, \
                         patch.object(updater, "reconcile_after_adjudication") as reconcile:
                        with self.assertRaisesRegex(RuntimeError, "Actualizacion incompleta.*260922_lis_sec"):
                            updater.run_mode(data, mode, {}, "2026-2027", context)
                    self.assertEqual(data, before)
                    apply_start.assert_not_called()
                    apply_course.assert_not_called()
                    context.apply.assert_not_called()
                    reconcile.assert_not_called()

    def test_ambiguity_error_lists_every_post_requiring_owner_review(self) -> None:
        posts, statuses = [], []
        for slot, name in (("907991", "PRUEBA, MIGUEL"), ("907992", "PRUEBA, MARTA")):
            block = [f"115 {name} Voluntaria", f"{slot} LOCALIDAD(12002671)IES PRUEBA",
                     "277 / AMBIT SOCIOLINGUISTIC", "6 horas SUBSTITUCIO INDETERMINADA Adjudicat"]
            posts.append(updater.parse_block(block, "secundaria", ("211", "ANGLES"), require_matching_specialty=False))
            statuses.extend([updater.StatusRecord(115, name, "211", "A"),
                             updater.StatusRecord(466, name, "204", "A")])
        with self.assertRaises(ValueError) as result:
            updater.resolve_program_assignments(posts, statuses, {"204": "CASTELLANO", "211": "ANGLES"})
        message = str(result.exception)
        for value in ("Ambiguous originating pool", "907991", "907992", "PRUEBA, MIGUEL", "PRUEBA, MARTA"):
            self.assertIn(value, message)


if __name__ == "__main__":
    unittest.main()
