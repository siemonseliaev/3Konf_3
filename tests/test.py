import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
TESTS_DIR = PROJECT_ROOT / "tests"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import assembler

EXPECTED_SPEC_COUNT = 4
EXPECTED_TOTAL_BYTES = 34
EXIT_OK = 0
EXIT_ERROR = 1

EXPECTED_SPEC_REPRS = [
    "(A=8, B=877, C=496)",
    "(A=28, B=479, C=601, D=23)",
    "(A=4, B=943, C=40, D=994)",
    "(A=11, B=940, C=46)",
]


class TestAssembler(unittest.TestCase):
    """Модульные тесты для ассемблера УВМ."""

    def test_spec_tests_ir(self) -> None:
        """Проверяет IR команд из spec_tests.json."""
        spec_path = TESTS_DIR / "spec_tests.json"
        raw_text = spec_path.read_text(encoding="utf-8")
        program = assembler.assemble_program(json.loads(raw_text))

        self.assertEqual(len(program), EXPECTED_SPEC_COUNT)
        actual_reprs = [instr.to_spec_repr() for instr in program]
        self.assertEqual(actual_reprs, EXPECTED_SPEC_REPRS)

    def test_cli_generates_binary(self) -> None:
        """Проверяет запись бинарного файла через main()."""
        spec_path = TESTS_DIR / "spec_tests.json"
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_path = Path(tmp_dir) / "out.bin"
            exit_code = assembler.main(
                [str(spec_path), str(out_path), "--test"]
            )
            self.assertEqual(exit_code, EXIT_OK)
            self.assertTrue(out_path.exists())
            self.assertEqual(out_path.stat().st_size, EXPECTED_TOTAL_BYTES)

    def test_invalid_opcode_raises(self) -> None:
        """Проверяет обработку неизвестной операции."""
        bad_program = [{"op": "unknown_op", "B": 1}]
        with self.assertRaises(ValueError):
            assembler.assemble_program(bad_program)

    def test_missing_field_raises(self) -> None:
        """Проверяет ошибку при нехватке обязательных полей команды."""
        bad_program = [{"op": "load_const", "B": 10}]
        with self.assertRaises(ValueError):
            assembler.assemble_program(bad_program)

    def test_field_overflow_raises(self) -> None:
        """Проверяет ошибку при выходе поля за битовый диапазон."""
        program = assembler.assemble_program(
            [{"op": "load_const", "B": 1, "C": 1 << 40}]
        )
        with self.assertRaises(ValueError):
            program[0].encode_bytes()

    def test_cli_returns_error_on_bad_input(self) -> None:
        """Проверяет код возврата при битом входном файле."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            bad_json = Path(tmp_dir) / "bad.json"
            out_path = Path(tmp_dir) / "out.bin"
            bad_json.write_text('{"op": "load_const"}', encoding="utf-8")

            exit_code = assembler.main([str(bad_json), str(out_path)])
            self.assertEqual(exit_code, EXIT_ERROR)


if __name__ == "__main__":
    unittest.main()