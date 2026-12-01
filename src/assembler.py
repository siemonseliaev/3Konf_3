import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any

MIN_UNSIGNED_VALUE = 0
BIT_WIDTH_OFFSET = 1
BYTE_ORDER_LITTLE = "little"
HEX_BYTE_WIDTH = 2
EXIT_SUCCESS = 0
EXIT_FAILURE = 1


@dataclass(frozen=True)
class CommandSpec:
    """Спецификация формата и битовой раскладки команды УВМ."""

    opcode: int
    size_bytes: int
    fields_order: tuple[str, ...]
    user_fields: tuple[str, ...]
    bit_ranges: dict[str, tuple[int, int]]


@dataclass(frozen=True)
class InstructionIR:
    """Промежуточное представление разобранной команды УВМ."""

    op: str
    size_bytes: int
    fields: dict[str, int]
    bit_ranges: dict[str, tuple[int, int]]

    def format_fields(self) -> str:
        """Возвращает значения полей команды в текстовом виде."""
        parts = [f"{name}={val}" for name, val in self.fields.items()]
        return f"({', '.join(parts)})"

    def encode_bytes(self) -> bytes:
        """Упаковывает поля команды в байты машинного кода (little-endian)."""
        word = MIN_UNSIGNED_VALUE
        for name, value in self.fields.items():
            start_bit, end_bit = self.bit_ranges[name]
            width = end_bit - start_bit + BIT_WIDTH_OFFSET
            max_val = (1 << width) - BIT_WIDTH_OFFSET
            if value < MIN_UNSIGNED_VALUE or value > max_val:
                raise ValueError(
                    f"Поле '{name}'={value} не помещается в биты "
                    f"{start_bit}..{end_bit} "
                    f"(диапазон: {MIN_UNSIGNED_VALUE}..{max_val})"
                )
            word |= (value & max_val) << start_bit
        return word.to_bytes(self.size_bytes, byteorder=BYTE_ORDER_LITTLE)


COMMAND_SPECS: dict[str, CommandSpec] = {
    "load_const": CommandSpec(
        opcode=8,
        size_bytes=8,
        fields_order=("A", "B", "C"),
        user_fields=("B", "C"),
        bit_ranges={"A": (0, 4), "B": (5, 33), "C": (34, 63)},
    ),
    "read_mem": CommandSpec(
        opcode=28,
        size_bytes=9,
        fields_order=("A", "B", "C", "D"),
        user_fields=("B", "C", "D"),
        bit_ranges={
            "A": (0, 4),
            "B": (5, 33),
            "C": (34, 62),
            "D": (63, 68),
        },
    ),
    "write_mem": CommandSpec(
        opcode=4,
        size_bytes=9,
        fields_order=("A", "B", "C", "D"),
        user_fields=("B", "C", "D"),
        bit_ranges={
            "A": (0, 4),
            "B": (5, 33),
            "C": (34, 39),
            "D": (40, 68),
        },
    ),
    "bitreverse": CommandSpec(
        opcode=11,
        size_bytes=8,
        fields_order=("A", "B", "C"),
        user_fields=("B", "C"),
        bit_ranges={"A": (0, 4), "B": (5, 33), "C": (34, 62)},
    ),
}


def assemble_instruction(idx: int, item: Any) -> InstructionIR:
    """Проверяет одну команду и переводит её в InstructionIR."""
    if not isinstance(item, dict):
        raise ValueError(f"Команда #{idx} должна быть объектом JSON.")
    op = item.get("op")
    if not isinstance(op, str) or op not in COMMAND_SPECS:
        raise ValueError(f"Команда #{idx}: неизвестная операция '{op}'.")
    spec = COMMAND_SPECS[op]
    expected = set(spec.user_fields)
    actual = {key for key in item if key != "op"}
    if actual != expected:
        raise ValueError(
            f"Команда #{idx} ('{op}'): ожидаются поля "
            f"{sorted(expected)}, получены {sorted(actual)}."
        )
    values: dict[str, int] = {"A": spec.opcode}
    for field_name in spec.user_fields:
        val = item[field_name]
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(
                f"Команда #{idx} ('{op}'), поле '{field_name}': "
                f"ожидается целое число."
            )
        values[field_name] = val
    ordered = {name: values[name] for name in spec.fields_order}
    return InstructionIR(op, spec.size_bytes, ordered, spec.bit_ranges)


def assemble_program(source_data: Any) -> list[InstructionIR]:
    """Преобразует список команд из JSON в промежуточное представление."""
    if not isinstance(source_data, list):
        raise ValueError(
            "Корневой элемент программы в JSON должен быть списком команд."
        )
    return [assemble_instruction(i, cmd) for i, cmd in enumerate(source_data)]


def encode_program(program: list[InstructionIR]) -> bytes:
    """Формирует последовательность байт машинного кода всей программы."""
    buffer = bytearray()
    for instr in program:
        buffer.extend(instr.encode_bytes())
    return bytes(buffer)


def format_hex_bytes(data: bytes) -> str:
    """Форматирует последовательность байт в строку шестнадцатеричных кодов."""
    return ", ".join(f"0x{byte:0{HEX_BYTE_WIDTH}X}" for byte in data)


def write_binary_file(output_path: str, binary_data: bytes) -> int:
    """Записывает машинный код в бинарный файл и возвращает его размер."""
    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_path, "wb") as file_obj:
        file_obj.write(binary_data)
    return len(binary_data)


def print_test_output(program: list[InstructionIR]) -> None:
    """Выводит промежуточное представление и байты команд в консоль."""
    print("Машинный код (байты):")
    for idx, instr in enumerate(program):
        encoded = instr.encode_bytes()
        fields_str = instr.format_fields()
        hex_str = format_hex_bytes(encoded)
        print(
            f"[{idx}] {instr.op} {fields_str} "
            f"({instr.size_bytes} Б): {hex_str}"
        )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(
        description="Ассемблер УВМ — Этап 2: формирование машинного кода."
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
        help="Режим тестирования: вывести машинный код команд в байтах.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Точка входа консольной утилиты ассемблера второго этапа."""
    args = parse_args(argv)
    try:
        with open(args.input_path, "r", encoding="utf-8") as file_obj:
            source_data = json.loads(file_obj.read())
        program = assemble_program(source_data)
        binary_data = encode_program(program)
        written_bytes = write_binary_file(args.output_path, binary_data)
    except Exception as exc:
        print(f"Ошибка ассемблирования: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(f"Размер двоичного файла: {written_bytes} байт")
    if args.test:
        print_test_output(program)
    return EXIT_SUCCESS


if __name__ == "__main__":
    raise SystemExit(main())