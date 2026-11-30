import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any

MIN_FIELD_VALUE = 0
SINGLE_BIT_WIDTH = 1
BYTE_MASK = 0xFF


@dataclass(frozen=True)
class InstructionIR:
    """Внутреннее (промежуточное) представление команды УВМ."""

    op: str
    size_bytes: int
    fields: dict[str, int]
    bit_ranges: dict[str, tuple[int, int]]

    def to_spec_repr(self) -> str:
        """Формат полей и значений, как в тестах спецификации УВМ."""
        parts = [f"{k}={v}" for k, v in self.fields.items()]
        return f"({', '.join(parts)})"

    def _encode_field(self, name: str, value: int) -> int:
        """Проверяет диапазон поля и возвращает сдвинутое значение."""
        start_bit, end_bit = self.bit_ranges[name]
        width = end_bit - start_bit + SINGLE_BIT_WIDTH
        mask = (SINGLE_BIT_WIDTH << width) - SINGLE_BIT_WIDTH
        if value < MIN_FIELD_VALUE or value > mask:
            raise ValueError(
                f"Поле '{name}'={value} вне битов "
                f"{start_bit}..{end_bit} "
                f"({MIN_FIELD_VALUE}..{mask})"
            )
        return (value & mask) << start_bit

    def encode_bytes(self) -> bytes:
        """Упаковывает поля команды в последовательность байт."""
        word = 0
        for name, value in self.fields.items():
            word |= self._encode_field(name, value)
        return word.to_bytes(self.size_bytes, byteorder="little")


COMMAND_SPECS: dict[str, dict[str, Any]] = {
    "load_const": {
        "opcode": 8,
        "size_bytes": 8,
        "fields_order": ("A", "B", "C"),
        "user_fields": ("B", "C"),
        "bit_ranges": {
            "A": (0, 4),
            "B": (5, 33),
            "C": (34, 63),
        },
    },
    "read_mem": {
        "opcode": 28,
        "size_bytes": 9,
        "fields_order": ("A", "B", "C", "D"),
        "user_fields": ("B", "C", "D"),
        "bit_ranges": {
            "A": (0, 4),
            "B": (5, 33),
            "C": (34, 62),
            "D": (63, 68),
        },
    },
    "write_mem": {
        "opcode": 4,
        "size_bytes": 9,
        "fields_order": ("A", "B", "C", "D"),
        "user_fields": ("B", "C", "D"),
        "bit_ranges": {
            "A": (0, 4),
            "B": (5, 33),
            "C": (34, 39),
            "D": (40, 68),
        },
    },
    "bitreverse": {
        "opcode": 11,
        "size_bytes": 8,
        "fields_order": ("A", "B", "C"),
        "user_fields": ("B", "C"),
        "bit_ranges": {
            "A": (0, 4),
            "B": (5, 33),
            "C": (34, 62),
        },
    },
}


def _validate_command_fields(
    idx: int, op: str, item: dict[str, Any], user_fields: tuple[str, ...]
) -> None:
    """Проверяет набор полей команды в описании JSON."""
    required_fields = set(user_fields)
    provided_fields = {k for k in item.keys() if k != "op"}
    if provided_fields != required_fields:
        raise ValueError(
            f"Команда #{idx} ('{op}'): ожидаются поля "
            f"{sorted(required_fields)}, получены {sorted(provided_fields)}."
        )


def _extract_user_fields(
    idx: int, op: str, item: dict[str, Any], user_fields: tuple[str, ...]
) -> dict[str, int]:
    """Извлекает и проверяет целочисленные значения полей команды."""
    result: dict[str, int] = {}
    for field_name in user_fields:
        val = item[field_name]
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(
                f"Команда #{idx} ('{op}'), поле '{field_name}': "
                f"ожидается целое число."
            )
        result[field_name] = val
    return result


def assemble_instruction(idx: int, item: Any) -> InstructionIR:
    """Преобразует описание одной команды из JSON в InstructionIR."""
    if not isinstance(item, dict):
        raise ValueError(f"Команда #{idx} должна быть объектом JSON.")

    op = item.get("op")
    spec = COMMAND_SPECS.get(op) if isinstance(op, str) else None
    if spec is None:
        raise ValueError(f"Команда #{idx}: неизвестная операция '{op}'.")

    user_fields: tuple[str, ...] = spec["user_fields"]
    _validate_command_fields(idx, op, item, user_fields)

    fields_values: dict[str, int] = {"A": spec["opcode"]}
    fields_values.update(_extract_user_fields(idx, op, item, user_fields))

    ordered_fields = {
        name: fields_values[name] for name in spec["fields_order"]
    }
    return InstructionIR(
        op=op,
        size_bytes=spec["size_bytes"],
        fields=ordered_fields,
        bit_ranges=spec["bit_ranges"],
    )


def assemble_program(source_data: Any) -> list[InstructionIR]:
    """Преобразует распарсенный JSON-код программы в IR."""
    if not isinstance(source_data, list):
        raise ValueError(
            "Корень программы в JSON должен быть списком команд."
        )

    return [
        assemble_instruction(idx, item)
        for idx, item in enumerate(source_data)
    ]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(
        description=(
            "Ассемблер УВМ — Этап 1: перевод программы в промежуточное "
            "представление."
        )
    )
    parser.add_argument(
        "input_path",
        help="Путь к исходному файлу с текстом программы (JSON).",
    )
    parser.add_argument(
        "output_path",
        help="Путь к двоичному файлу-результату.",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Режим тестирования: вывести внутреннее представление команд.",
    )
    return parser.parse_args(argv)


def build_ir_from_file(input_path: str) -> list[InstructionIR]:
    """Читает JSON-файл программы и собирает список инструкций IR."""
    with open(input_path, "r", encoding="utf-8") as f:
        raw_text = f.read()
    source_data = json.loads(raw_text)
    return assemble_program(source_data)


def _encode_program_bytes(ir_program: list[InstructionIR]) -> bytes:
    """Упаковывает все инструкции IR в единый байтовый массив."""
    binary_blob = bytearray()
    for instr in ir_program:
        try:
            binary_blob.extend(instr.encode_bytes())
        except ValueError as exc:
            raise ValueError(
                f"Ошибка упаковки команды '{instr.op}': {exc}"
            ) from exc
    return bytes(b & BYTE_MASK for b in binary_blob)


def write_binary_output(
    output_path: str, ir_program: list[InstructionIR]
) -> None:
    """Упаковывает инструкции IR и записывает двоичный файл."""
    encoded_data = _encode_program_bytes(ir_program)

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, "wb") as f:
        f.write(encoded_data)


def _print_test_ir(ir_program: list[InstructionIR]) -> None:
    """Выводит внутреннее представление программы в режиме --test."""
    print("Внутреннее представление программы:")
    for idx, instr in enumerate(ir_program):
        print(f"[{idx}] {instr.op}: {instr.to_spec_repr()}")


def main(argv: list[str] | None = None) -> int:
    """Точка входа консольной утилиты ассемблера."""
    args = parse_args(argv)

    try:
        ir_program = build_ir_from_file(args.input_path)
        write_binary_output(args.output_path, ir_program)
    except Exception as exc:
        print(f"Ошибка ассемблирования: {exc}", file=sys.stderr)
        return 1

    if args.test:
        _print_test_ir(ir_program)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())