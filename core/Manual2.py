# Manual2.py
# Класс, представляющий руководство по эксплуатации: обновление таблиц
# уставок, суммарной таблицы сигналов и перечня сокращений в latex-проекте.
#
# Оформление таблиц приложений приведено к стилю из latex_table_format.tex
# (booktabs + colortbl, шапка unimain, повтор шапки на новых страницах).
#
# Главное правило: теги '%===m>' / '%===m' / '%===t2' остаются на своих
# местах. Меняется только содержимое между ними и служебные части longtable
# (шапка, повтор шапки, нижние колонтитулы). Вложенные longtable не
# появляются: таблица всегда пересобирается целиком, а теги остаются
# внутри неё на своих местах.

import os
import re
import shutil
from pathlib import Path

from core.SettingBlanc2 import SettingBlanc
from core.UnitConverter import (DEFAULT_TIME_UNIT, DEFAULT_UNIT_TYPE,
                                SUFFIX_MARKER_LATEX, with_suffix)
from logger.logger import Logger
from utils.abbrs import start_abbr
from utils.latex import (escape_latex, escape_name, format_mark, format_numeric,
                         parse_note_to_latex)

START_SETTINGS_TAG = '%===m>'
END_SETTINGS_TAG = '%===m\n'
SUMM_TABLE_TAG = '%===t2\n'

# ------------------------------------- оформление (см. latex_table_format.tex)

SETTINGS_HEADERS = (
    'Наименование',
    'Значение / Диапазон',
    'Ед. изм.',
    'Шаг',
    'Значение по умолчанию',
)
SETTINGS_COLUMNS = len(SETTINGS_HEADERS)

# Ширины столбцов таблицы уставок (в см) — здесь их и нужно менять.
# Порядок колонок: Наименование, Значение / Диапазон, Ед. изм., Шаг,
# Значение по умолчанию.
SETTINGS_SPEC = (
    r'>{\raggedright\arraybackslash}m{4.5cm}'
    r'>{\centering\arraybackslash}m{4.5cm}'
    r'>{\centering\arraybackslash}m{2.2cm}'
    r'>{\centering\arraybackslash}m{2.0cm}'
    r'>{\centering\arraybackslash}m{3.0cm}'
)

SIGNALS_HEADERS = (
    'Сигнал',
    'Наименование сигнала на ФСУ',
    'Дискр. входы',
    'Вых. реле',
    'СД',
    'ФК',
    'Журнал',
    'РАС',
    'Пуск РАС',
)
SIGNALS_COLUMNS = len(SIGNALS_HEADERS)

# Ширины столбцов таблицы сигналов (в см) — здесь их и нужно менять.
# Порядок колонок: Сигнал, Наименование сигнала на ФСУ, Дискр. вх.,
# Вых. реле, СД, ФК, Журнал, РАС, Пуск РАС.
# Столбец «Наименование сигнала на ФСУ» при SHOW_FSU_COLUMN = False
# убирается автоматически — его ширину можно не учитывать.
SIGNALS_SPEC = (
    r'>{\raggedright\arraybackslash}m{4.6cm}'
    r'>{\raggedright\arraybackslash}m{3.4cm}'
    r'>{\centering\arraybackslash}m{1.55cm}'
    r'>{\centering\arraybackslash}m{1.55cm}'
    r'>{\centering\arraybackslash}m{1.55cm}'
    r'>{\centering\arraybackslash}m{1.55cm}'
    r'>{\centering\arraybackslash}m{1.55cm}'
    r'>{\centering\arraybackslash}m{1.55cm}'
    r'>{\centering\arraybackslash}m{1.6cm}'
)

# Заполнять ли таблицу на всю полосу набора.
# False — ширины столбцов берутся из SETTINGS_SPEC / SIGNALS_SPEC как есть
#         (уменьшаются, только если таблица не помещается);
# True  — колонки пропорционально растягиваются на всю ширину полосы.
FILL_PAGE_WIDTH = False

# Показывать столбец «Наименование сигнала на ФСУ» в таблице сигналов.
# False — столбец убирается из шапки, данных и спецификации таблицы.
SHOW_FSU_COLUMN = False

# Таблицу сигналов выводить на вертикальном A4 (True — на альбомном).
SIGNALS_PAGE_LANDSCAPE = False

# Признак заголовка столбца «Наименование сигнала на ФСУ» в шапке файла
SIGNAL_FSU_HEADER = 'наименование сигнал'

COLOR_HEADER = 'unimain'
COLOR_GROUP_1 = 'unimain!15'
COLOR_GROUP_2 = 'unimain!12'
COLOR_ROW_ODD = 'unimain!8'
COLOR_ROW_EVEN = 'unimain!2'

# Параметры вёрстки таблицы (см. latex_table_format.tex)
TABLE_EXTRAROWHEIGHT = '0.03cm'
TABLE_ARRAYSTRETCH = '1.15'
TABLE_TABCOLSEP = 8.0

_RE_CAPTION = re.compile(r'\\caption\s*\{')
_RE_CAPTION_STAR = re.compile(r'\\caption\*')
_RE_ROWCOLOR_ONLY = re.compile(r'^\s*\\rowcolor\s*\{[^{}]*\}\s*$')


class Manual:
    """Руководство по эксплуатации (РЭ) в формате latex."""

    def __init__(self, device_data, unit_type=DEFAULT_UNIT_TYPE,
                 time_unit=DEFAULT_TIME_UNIT, convert_step=True, use_fsu=True):
        self.device_data = device_data
        self.unit_type = unit_type
        self.time_unit = time_unit
        self.convert_step = bool(convert_step)
        self.use_fsu = bool(use_fsu)
        self.path_to_latex_desc = device_data["path_to_latex_desc"]
        self.path_to_ru_desc = device_data["path_to_ru_desc"]

        self.setting_blanc = SettingBlanc(self.device_data, unit_type=unit_type,
                                          time_unit=time_unit,
                                          convert_step=convert_step,
                                          use_fsu=use_fsu)

    # --------------------------------------------------------------- утилиты

    def _read_lines(self, path):
        with open(path, 'r', encoding='utf-8') as file:
            return file.readlines()

    @staticmethod
    def _write_lines_with_backup(path, lines):
        """Сохраняет файл через временный и один раз делает копию *.orig.bak.

        Копия создаётся только при первом изменении файла и никогда не
        перезаписывается: даже после десятков прогонов в ней остаётся
        исходная версия до вмешательства скрипта. Подкладывать её обратно
        не требуется — таблицы пересобираются из данных и заголовков по
        умолчанию и самовосстанавливаются при повторном запуске.
        """
        path = str(path)
        backup_path = path + '.orig.bak'
        if not os.path.exists(backup_path):
            shutil.copy2(path, backup_path)
            Logger.info(f"Сохранена исходная копия файла: {backup_path}")

        tmp_path = path + '.tmp'
        try:
            with open(tmp_path, 'w', encoding='utf-8') as file:
                file.writelines(lines)
            try:
                os.replace(tmp_path, path)
            except OSError:
                # Сетевые шары иногда не позволяют атомарный replace
                with open(path, 'w', encoding='utf-8') as file:
                    file.writelines(lines)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    # ---------------------------------------------- вспомогательные разборы

    @staticmethod
    def _unwrap_command(text, command, argument=1):
        """Достаёт содержимое аргумента команды \\cmd{...}.

        ``argument`` — номер пары фигурных скобок (1 — первый, 2 — второй).
        Для \\textcolor{цвет}{текст} нужен второй аргумент.
        """
        token = '\\' + command
        result = []
        index = 0
        while True:
            position = text.find(token, index)
            if position < 0:
                result.append(text[index:])
                break
            result.append(text[index:position])

            cursor = position + len(token)
            found = None
            for _ in range(argument):
                brace = text.find('{', cursor)
                if brace < 0:
                    found = None
                    break
                depth = 0
                scan = brace
                while scan < len(text):
                    if text[scan] == '{':
                        depth += 1
                    elif text[scan] == '}':
                        depth -= 1
                        if depth == 0:
                            break
                    scan += 1
                if scan >= len(text):
                    found = None
                    break
                found = (brace + 1, scan)
                cursor = scan + 1

            if found is None:
                result.append(text[position:])
                break

            result.append(text[found[0]:found[1]])
            index = found[1] + 1

        return ''.join(result)

    @staticmethod
    def _strip_outer_braces(text):
        """Снимает внешнюю пару скобок, если она охватывает весь текст."""
        text = text.strip()
        if not (text.startswith('{') and text.endswith('}')):
            return text
        depth = 0
        for position, char in enumerate(text):
            if char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0 and position != len(text) - 1:
                    return text
        return text[1:-1].strip()

    @classmethod
    def _clean_header_cell(cls, cell):
        """Приводит ячейку шапки к «голому» тексту заголовка."""
        text = cell.strip()
        text = text.replace('\\\\', ' ').replace('\\hline', ' ')
        # \rowcolor{цвет} и \multicolumn оформление, текста не несут
        text = re.sub(r'\\rowcolor\s*\{[^{}]*\}', ' ', text)
        text = re.sub(r'\\multicolumn\s*\{[^{}]*\}\s*\{[^{}]*\}', ' ', text)
        text = re.sub(r'\\(centering|raggedright|raggedleft|arraybackslash)\b',
                      ' ', text)
        # \textcolor{цвет}{текст} — оставляем текст
        text = cls._unwrap_command(text, 'textcolor', argument=2)
        text = cls._unwrap_command(text, 'textbf')
        text = cls._strip_outer_braces(text)
        return ' '.join(text.split())

    @staticmethod
    def _split_row_cells(row):
        """Делит строку таблицы на ячейки по '&' (экранированный '&' не трогаем)."""
        return [cell.strip() for cell in re.split(r'(?<!\\)&', row)]

    @staticmethod
    def _is_hline(line):
        """Строка состоит только из \\hline."""
        return line.strip() == '\\hline'

    @staticmethod
    def _is_rowcolor_only(line):
        """Строка состоит только из \\rowcolor{...}."""
        return bool(_RE_ROWCOLOR_ONLY.match(line))

    @staticmethod
    def _is_booktabs_rule(line):
        """Строка состоит только из \\toprule / \\midrule / \\bottomrule."""
        return line.strip() in ('\\toprule', '\\midrule', '\\bottomrule')

    @staticmethod
    def _is_comment(line):
        """Комментарий LaTeX."""
        return line.lstrip().startswith('%')

    @staticmethod
    def _find_longtable_environments(lines):
        """Все пары (begin, end) окружений longtable в списке строк."""
        pattern = re.compile(r'\\begin\s*\{longtable\}|\\end\s*\{longtable\}')
        stack = []
        environments = []
        for index, line in enumerate(lines):
            for match in pattern.finditer(line):
                token = match.group(0)
                if token.startswith('\\begin'):
                    stack.append(index)
                elif stack:
                    environments.append((stack.pop(), index))
        return environments

    @staticmethod
    def _enclosing_environment(environments, index):
        """Наименьшее окружение longtable, содержащее строку с индексом index."""
        containing = [(begin, end) for begin, end in environments
                      if begin <= index <= end]
        if not containing:
            return None
        return min(containing, key=lambda item: item[1] - item[0])

    @staticmethod
    def _caption_text(line, start):
        """Текст внутри фигурных скобок, начиная с позиции start."""
        depth = 1
        position = start
        while position < len(line) and depth:
            if line[position] == '{':
                depth += 1
            elif line[position] == '}':
                depth -= 1
            position += 1
        if depth:
            return None
        return line[start:position - 1]

    @classmethod
    def _extract_label(cls, lines):
        """Первая метка \\label{...} из строк."""
        for line in lines:
            match = re.search(r'\\label\s*\{([^{}]+)\}', line)
            if match:
                return match.group(1).strip()
        return None

    @classmethod
    def _extract_caption(cls, lines):
        """Текст \\caption{...} из строк (без \\hfill и метки)."""
        for line in lines:
            match = _RE_CAPTION.search(line)
            if not match:
                continue
            text = cls._caption_text(line, match.end())
            if text is None:
                continue
            text = text.replace(r'\hfill\vspace{-0.5\baselineskip}', '').strip()
            if text:
                return text
        return None

    @staticmethod
    def _count_table_columns(spec_line):
        """Число колонок в спецификации longtable."""
        match = re.search(r'\\begin\s*\{longtable\}\s*\{', spec_line)
        if not match:
            return None

        # Содержимое внешней пары скобок спецификации
        depth = 1
        start = match.end()
        position = start
        while position < len(spec_line):
            if spec_line[position] == '{':
                depth += 1
            elif spec_line[position] == '}':
                depth -= 1
                if depth == 0:
                    break
            position += 1
        if depth:
            return None

        spec = spec_line[start:position]

        # Делим спецификацию по '|' верхнего уровня
        parts = []
        current = []
        inner = 0
        for char in spec:
            if char == '{':
                inner += 1
            elif char == '}':
                inner -= 1
            if char == '|' and inner == 0:
                parts.append(''.join(current))
                current = []
            else:
                current.append(char)
        parts.append(''.join(current))

        columns = sum(1 for part in parts if part.strip())
        if columns > 1:
            return columns

        # Вертикальных линеек нет — считаем колонки по их ширинам
        widths = re.findall(r'm\{\s*[0-9.]+\s*cm\s*\}', text)
        return len(widths) or None

    @staticmethod
    def _fit_row_to_columns(line, columns):
        """Приводит строку данных к числу колонок таблицы.

        Строки с \\multicolumn и служебные не трогаем.
        """
        if columns is None or '\\multicolumn' in line:
            return line

        stripped = line.strip()
        if not stripped or stripped.startswith(('\\end{', '\\begin{', '%')):
            return line
        if stripped in ('\\toprule', '\\midrule', '\\bottomrule'):
            return line

        cells = Manual._split_row_cells(line)
        if len(cells) == columns:
            return line

        if len(cells) < columns:
            # добираем пустыми ячейками, чтобы не было ошибки выравнивания
            padding = ' & '.join([''] * (columns - len(cells)))
            return ' & '.join(cells) + ' & ' + padding + r' \\' + '\n'

        Logger.warning(f"В строке таблицы {len(cells)} ячеек вместо {columns}: "
                       f"лишние отброшены")
        return ' & '.join(cells[:columns]) + r' \\' + '\n'

    @staticmethod
    def _fit_body(body, columns):
        """Приводит все строки данных к числу колонок таблицы."""
        if columns is None:
            return body
        return [Manual._fit_row_to_columns(line, columns) for line in body]

    # ---------------------------------------------- сборка частей longtable

    @staticmethod
    def _build_header_row(cells):
        """Шапка longtable: белый жирный текст на фоне unimain."""
        parts = [r'\textcolor{white}{\textbf{' + cell + r'}}' for cell in cells]
        return (r'\rowcolor{' + COLOR_HEADER + r'} ' + ' & '.join(parts)
                + r' \\' + '\n')

    @staticmethod
    def _build_group_row(text, columns, level=1):
        """Строка-заголовок подраздела на всю ширину таблицы."""
        color = COLOR_GROUP_1 if level == 1 else COLOR_GROUP_2
        return (r'\rowcolor{' + color + r'} \multicolumn{' + str(columns or 1)
                + r'}{c}{\textbf{' + text + r'}} \\' + '\n')

    @staticmethod
    def _build_data_row(cells, index):
        """Строка данных с чередующимся фоном (unimain!6 / unimain!3)."""
        color = COLOR_ROW_ODD if index % 2 == 0 else COLOR_ROW_EVEN
        return r'\rowcolor{' + color + r'} ' + ' & '.join(cells) + r' \\' + '\n'

    @staticmethod
    def _build_continuation_caption(label):
        """Подпись «Продолжение таблицы …» для новых страниц.

        Если метки в файле нет — подпись без ссылки на \\ref.
        """
        if not label:
            return (r'\caption*{\hspace{3pt}\emph{Продолжение таблицы}'
                    + r'\hfill\vspace{-0.5\baselineskip}}}\\' + '\n')
        return (r'\caption*{\hspace{3pt}\emph{Продолжение таблицы \ref{'
                + label + r'}\hfill\vspace{-0.5\baselineskip}}}\\' + '\n')

    # ------------------------------------------------------- таблицы уставок

    def _render_latex_settings_block(self, settings_data, columns=SETTINGS_COLUMNS):
        """Строки latex-таблицы уставок по данным одного ФБ.

        Возвращаются только строки данных (и заголовки подразделов):
        окружение longtable, шапка и колонтитулы пересобираются
        при обновлении таблицы.
        """
        def render_row(row):
            suffix = row.get("suffix")
            return [
                escape_name(row.get("col2")),
                with_suffix(parse_note_to_latex(row.get("col3")),
                            suffix, SUFFIX_MARKER_LATEX, wrap_range=True),
                format_numeric(row.get("col4"), escape_percent=True),
                with_suffix(format_numeric(row.get("col5")),
                            suffix, SUFFIX_MARKER_LATEX),
                with_suffix("" if row.get("col6") is None else str(row.get("col6")),
                            suffix, SUFFIX_MARKER_LATEX),
            ]

        table = []
        if settings_data.get("type") not in ("simple", "complex"):
            Logger.warning(f"Неизвестный тип блока уставок: {settings_data.get('type')}")
            return table

        if settings_data.get("type") == "simple":
            for index, row in enumerate(settings_data.get("rows", [])):
                table.append(self._build_data_row(render_row(row), index))
            return table

        subs = list(settings_data.get("sub_functions", []))
        if settings_data.get("rows"):
            # Уставки самого блока (источник fsu-information) — отдельной таблицей
            subs.insert(0, {"subtitle": settings_data.get("func_name", ""),
                            "rows": settings_data["rows"]})

        row_index = 0
        for sub in subs:
            rows = sub.get("rows", [])
            if not rows:
                continue
            subtitle = sub.get("subtitle", "")
            if subtitle:
                if table:
                    table.append('\\midrule\n')
                table.append(self._build_group_row(escape_latex(subtitle), columns))
                row_index = 0
            for row in rows:
                table.append(self._build_data_row(render_row(row), row_index))
                row_index += 1

        return table

    def renew_setting_tables_re(self):
        """Обновляет таблицы уставок в приложении «Уставки» РЭ."""
        # Сначала собираем блоки выбранным источником (fsu или GROUPING),
        # чтобы сопоставление ФБ шло по актуальным именам
        if not self.setting_blanc.base_structure:
            self.setting_blanc.get_all_settings()
        mapping = self.setting_blanc.maps

        path_to_desc = (self.device_data.get("path_to_latex_desc") or '').rstrip('/\\')
        if not path_to_desc:
            Logger.error("Error: path_to_latex_desc is empty or missing")
            return

        candidates = [
            os.path.join(path_to_desc, "Приложение. Уставки", "settings.tex"),
            os.path.join(path_to_desc, "Приложение. Уставки", "_latex", "appset.tex"),
        ]
        path = next((item for item in candidates if os.path.exists(item)), None)
        if path is None:
            Logger.error("Не найден файл уставок: " + " или ".join(candidates))
            return

        content = self._read_lines(path)

        def build_body(tag_line, columns=SETTINGS_COLUMNS, skip_column=None):
            """Строки данных для блока тега (None — оставить как есть)."""
            fb, ln = self._parse_start_tag(tag_line)
            mapped = mapping.get(fb, '-')
            if mapped == '-':
                Logger.warning(
                    f"Функциональный блок {fb} ({ln}) есть в описании latex, "
                    f"но отсутствует в файле поддержки устройства")
                return None

            settings_data = self.setting_blanc.get_table_settings_latex(fb)
            if not settings_data:
                Logger.error(f"Не найдено уставок для ФБ: {fb}, Функция: {ln}.")
                return None

            body = self._render_latex_settings_block(settings_data, columns)
            if not body:
                return None

            return body

        styled = self._apply_tables(
            content,
            tag_start=lambda line: line.startswith(START_SETTINGS_TAG),
            tag_end=lambda line: line.strip() == END_SETTINGS_TAG.strip(),
            build_body=build_body,
            headers=SETTINGS_HEADERS,
            default_spec=SETTINGS_SPEC,
            use_default_spec=True,
            use_default_headers=True,
        )

        if styled != content:
            self._write_lines_with_backup(path, styled)
            Logger.info(f"Файл обновлён: {path}")
        else:
            Logger.info(f"Изменений в файле нет: {path}")

    @staticmethod
    def _parse_start_tag(raw_tag):
        """Парсит тег '%===m>FB|Функция' → (FB, Функция)."""
        parts = raw_tag[6:].split('|')
        if len(parts) not in (1, 2):
            raise ValueError(f"Неверный формат тега: {raw_tag}")

        path_part = parts[0].strip()
        function_name = parts[1].strip() if len(parts) == 2 and parts[1].strip() else "-"
        return path_part, function_name

    # --------------------------------------------- суммарная таблица сигналов

    def renew_sum_table_latex(self):
        """Обновляет суммарную таблицу сигналов (приложение А) в РЭ."""
        path_to_tex = (Path(self.device_data["path_to_latex_desc"])
                       / "Приложение. Сигналы" / "_latex" / "appsign.tex")

        if not path_to_tex.exists():
            Logger.error(f"Файл описания приложения суммарных сигналов не найден: {path_to_tex}")
            return

        content = self._read_lines(path_to_tex)

        def build_body(tag_line, columns=SIGNALS_COLUMNS, skip_column=None):
            """Строки данных суммарной таблицы сигналов."""
            body = self._generate_summ_table_latex(columns, skip_column)
            if not body:
                Logger.warning("Сгенерирована пустая таблица суммарных сигналов! "
                               "Оставляем старую.")
                return None
            return body

        # Столбец «Наименование сигнала на ФСУ» можно отключить флагом
        skip_column = None if SHOW_FSU_COLUMN else 1

        if not SIGNALS_PAGE_LANDSCAPE and any(
                '\\begin{landscape}' in line for line in content):
            Logger.warning(
                "Таблица сигналов рассчитана на вертикальный A4, но в файле "
                "остался \\begin{landscape} — таблица окажется на "
                "альбомной странице. Уберите окружение landscape из файла.")

        styled = self._apply_tables(
            content,
            tag_start=lambda line: line.strip() == SUMM_TABLE_TAG.strip(),
            tag_end=lambda line: line.strip() == SUMM_TABLE_TAG.strip(),
            build_body=build_body,
            headers=SIGNALS_HEADERS,
            default_spec=SIGNALS_SPEC,
            use_default_spec=True,
            skip_column=skip_column,
            skip_header=SIGNAL_FSU_HEADER,
            page_landscape=SIGNALS_PAGE_LANDSCAPE,
            use_default_headers=True,
        )

        if styled != content:
            self._write_lines_with_backup(path_to_tex, styled)
            Logger.info(f"Файл обновлён: {path_to_tex}")
        else:
            Logger.info(f"Изменений в файле нет: {path_to_tex}")

    def _generate_summ_table_latex(self, columns=SIGNALS_COLUMNS,
                                   skip_column=None):
        """Генерирует строки суммарной таблицы сигналов для latex."""
        table = []
        reg_data = self.setting_blanc.order_handler.get_data_for_registration()

        for section in reg_data:
            if section["main_title"] != "Сигналы функциональной логики":
                continue

            for subsection in section.get("subsections", []):
                name = subsection["title"].split("_")[0]
                if "GOOSE" in name or "Блок измерений" in name:
                    continue

                header = self.setting_blanc.abbr_dict.get(name, name)
                if table:
                    table.append('\\midrule\n')
                table.append(self._build_group_row(escape_latex(header), columns))

                for table_data in subsection["tables"]:
                    self._append_summ_subtable(
                        table, table_data, header_needed=header,
                        subsection_title=subsection["title"], columns=columns,
                        skip_column=skip_column)

        return table

    def _append_summ_subtable(self, table, table_data, header_needed,
                              subsection_title, columns=SIGNALS_COLUMNS,
                              skip_column=None):
        """Добавляет в таблицу подраздел (таблицу) сигналов."""
        title = table_data["title"]
        header2 = title.replace('_', r'\_')

        data_rows = []
        for param_name in table_data["parameters"]:
            row_info = self.setting_blanc.config_handler.get_param_info(param_name)
            if not row_info:
                continue

            full_description = row_info.get("fullDescription", "")
            applied_description = row_info.get("appliedDescription", "")
            if row_info.get("type") != 3:
                continue
            if str(applied_description).startswith(('MMS', 'GOOSE', 'ИЧМ', 'АСУ:')):
                continue

            order_handler = self.setting_blanc.order_handler
            in_outputs = order_handler.is_in_outputs_tree(param_name)
            in_inputs = order_handler.is_in_inputs_tree(param_name)
            in_hmi = order_handler.is_in_hmi_sign_tree(param_name)
            in_digital = order_handler.is_in_digit_sign_tree(param_name)

            is_function_key = str(applied_description).startswith('ФК:')
            data_rows.append((
                full_description,
                applied_description,
                "+" if in_inputs else "-",
                "+" if in_outputs else "-",
                "+" if in_hmi else "-",
                "+" if is_function_key else "-",
                "+" if in_digital else "-",
                "+" if in_digital else "-",
                "+" if in_digital else "-",
            ))

        if data_rows:
            if (title != 'БУ'
                    and header_needed != header2
                    and subsection_title != title):
                table.append('\\midrule\n')
                table.append(self._build_group_row(escape_latex(title), columns,
                                                   level=2))

            for index, row in enumerate(data_rows):
                table.append(self._build_data_row(
                    self._generate_summ_row(row, skip_column), index))

    def _generate_summ_row(self, row, skip_column=None):
        """Ячейки строки суммарной таблицы сигналов."""
        cells = [
            escape_name(row[0]),
            escape_name(row[1]),
        ]
        cells.extend(format_mark(value) for value in row[2:9])
        return self._skip_cell(cells, skip_column)

    # ------------------------------------------------- оформление longtable

    _RE_OPEN_TABLE = re.compile(r'\\startTable\s*\{')
    _RE_OPEN_LONG = re.compile(r'\\begin\s*\{longtable\}')
    _RE_CLOSE_TABLE = re.compile(r'\\stopTable\b')
    _RE_CLOSE_LONG = re.compile(r'\\end\s*\{longtable\}')
    _RE_TABCOLSEP = re.compile(
        r'(\\setlength\s*\{\\tabcolsep\}\s*\{)\s*([0-9.]+)\s*(pt)\s*(\})')
    _RE_EXTRAROWHEIGHT = re.compile(
        r'(\\setlength\s*\{\\extrarowheight\}\s*\{)\s*([0-9.]+)\s*cm\s*(\})')
    _RE_ARRAYSTRETCH = re.compile(
        r'(\\renewcommand\s*\{\\arraystretch\}\s*\{)\s*([0-9.]+)\s*(\})')

    # Минимальный отступ между колонками, если таблица не помещается
    TABLE_TABCOLSEP_MIN = 4.0
    # Минимальная ширина колонки: ниже содержимое ячейки не помещается
    TABLE_COLUMN_MIN = 1.5
    # Допустимое превышение ширины полосы (см)
    WIDTH_TOLERANCE = 0.05

    def _apply_tables(self, content, tag_start, tag_end, build_body, headers,
                      default_spec, use_default_spec=False, skip_column=None,
                      page_landscape=None, skip_header=None,
                      use_default_headers=False, stretch=None):
        """Обновляет содержимое блоков тегов и оформляет таблицы.

        Теги остаются на своих местах: заменяются только строки данных между
        ними. Служебные части longtable (шапка, повтор шапки, колонтитулы)
        приводятся к стилю latex_table_format.tex.

        Таблица может быть задана двумя способами:
          * макросами \\startTable{...}{метка} ... \\stopTable
            (макрос сам открывает longtable, см. settings_macros.tex);
          * явным окружением \\begin{longtable} ... \\end{longtable}.
        """
        result = list(content)
        available = self._available_text_width(result, page_landscape)

        for begin, end in reversed(self._table_regions(result)):
            region = result[begin:end + 1]
            blocks = self._tag_blocks(region, tag_start, tag_end)
            if not blocks:
                continue

            rebuilt, tabcolsep = self._rebuild_region(result, begin, end, blocks,
                                                      build_body, headers,
                                                      default_spec, available,
                                                      use_default_spec, skip_column,
                                                      skip_header,
                                                      use_default_headers,
                                                      stretch)
            if rebuilt is None:
                continue

            prefix, suffix = self._typography_for(result, begin, end, tabcolsep)

            # Старые параметры вёрстки перед таблицей убираем — новые
            # добавляются в prefix
            start = begin
            while start > 0 and self._is_typography_line(result[start - 1]):
                start -= 1

            # Старые сбросы параметров после таблицы убираем — новые
            # добавляются в suffix
            tail = end + 1
            while tail < len(result) and self._is_reset_line(result[tail]):
                tail += 1
            result[start:tail] = prefix + rebuilt + suffix

        # Теги, оказавшиеся вне таблиц: меняем только содержимое
        result = self._fill_loose_tags(result, tag_start, tag_end, build_body,
                                      len(headers), skip_column)

        return result

    @staticmethod
    def _is_set_line(line, name):
        """Задан ли параметр вёрстки (не его сброс)."""
        stripped = line.strip()
        if name == '\\extrarowheight':
            match = re.match(r'\\setlength\s*\{\\extrarowheight\}\s*\{'
                             r'\s*([0-9.]+)\s*cm\s*\}$', stripped)
            return bool(match and float(match.group(1)) > 0)
        if name == '\\arraystretch':
            match = re.match(r'\\renewcommand\s*\{\\arraystretch\}\s*\{'
                             r'\s*([0-9.]+)\s*\}$', stripped)
            return bool(match and float(match.group(1)) != 1.0)
        return False

    @staticmethod
    def _is_reset_line(line):
        """Строка сброса параметров вёрстки (\normalsize и прочее)."""
        stripped = line.strip()
        if stripped == '\\normalsize':
            return True
        if re.match(r'\\setlength\s*\{\\extrarowheight\}\s*\{\s*0(\.0+)?cm\s*\}$',
                    stripped):
            return True
        if re.match(r'\\renewcommand\s*\{\\arraystretch\}\s*\{\s*1(\.0+)?\s*\}$',
                    stripped):
            return True
        return False

    @staticmethod
    def _tag_blocks(lines, tag_start, tag_end):
        """Блоки тегов в строках: список пар (start, end) индексов.

        ``start`` — индекс открывающего тега, ``end`` — индекс закрывающего.
        """
        blocks = []
        index = 0
        total = len(lines)
        while index < total:
            if not tag_start(lines[index]):
                index += 1
                continue

            start = index
            index += 1
            while index < total and not tag_end(lines[index]):
                index += 1
            if index >= total:
                Logger.warning("Не найден закрывающий тег — блок оставлен как есть")
                blocks.append((start, total - 1))
                break
            blocks.append((start, index))
            index += 1
        return blocks

    def _raw_header_cells(self, region):
        """Ячейки шапки из файла — как есть, без обрезки."""
        # Шапку ищем только до конца первой шапки / начала колонтитула или
        # первого тега данных. Иначе в таблицах на \startTable ... \end{longtable}
        # (где \endfirsthead скрыт внутри макроса) захватывается последняя
        # строка данных.
        limit = len(region)
        for index, line in enumerate(region):
            stripped = line.lstrip()
            if ('\\endfirsthead' in line or '\\endhead' in line
                    or '\\endfoot' in line or '\\endlastfoot' in line
                    or stripped.startswith('%===')):
                limit = index
                break

        rule_index = None
        for index in range(limit - 1, -1, -1):
            if (self._is_hline(region[index])
                    or self._is_booktabs_rule(region[index])):
                rule_index = index
                break

        if rule_index is not None:
            for index in range(rule_index - 1, -1, -1):
                line = region[index]
                if (self._is_comment(line) or self._is_rowcolor_only(line)
                        or self._is_hline(line)
                        or self._is_booktabs_rule(line)
                        or line.strip().startswith('\\caption')
                        or line.strip().startswith('\\begin')):
                    continue
                cleaned = self._clean_row(line)
                if cleaned:
                    return cleaned
                break

        for index in range(limit):
            line = region[index]
            if '&' in line and not line.strip().startswith('\\multicolumn'):
                cleaned = self._clean_row(line)
                if cleaned:
                    return cleaned

        return []

    def _skip_is_present(self, region, skip_column, skip_header):
        """Есть ли в файле скрываемый столбец (по его заголовку)."""
        if skip_column is None:
            return False
        raw = self._raw_header_cells(region)
        if not raw or not (0 <= skip_column < len(raw)):
            return False
        if not skip_header:
            return True
        return skip_header.lower() in raw[skip_column].lower()

    def _header_cells(self, region, headers, columns, skip_column=None,
                      use_default=False):
        """Ячейки шапки: авторские из файла, иначе заданные по умолчанию.

        Шапка — строка между линией (\\hline/\\toprule) и \\endfirsthead.
        При ``use_default`` берутся только заданные заголовки.
        """
        if use_default:
            # Заголовки задаём свои — авторские из файла не используются
            return self._fit_header(self._skip_cell(list(headers), skip_column),
                                    columns)

        # Шапку ищем только до конца первой шапки / начала колонтитула или
        # первого тега данных. Иначе в таблицах на \startTable ... \end{longtable}
        # (где \endfirsthead скрыт внутри макроса) захватывается последняя
        # строка данных.
        limit = len(region)
        for index, line in enumerate(region):
            stripped = line.lstrip()
            if ('\\endfirsthead' in line or '\\endhead' in line
                    or '\\endfoot' in line or '\\endlastfoot' in line
                    or stripped.startswith('%===')):
                limit = index
                break

        rule_index = None
        for index in range(limit - 1, -1, -1):
            if self._is_hline(region[index]) or self._is_booktabs_rule(region[index]):
                rule_index = index
                break

        if rule_index is not None:
            for index in range(rule_index - 1, -1, -1):
                line = region[index]
                if (self._is_comment(line) or self._is_rowcolor_only(line)
                        or self._is_hline(line) or self._is_booktabs_rule(line)
                        or line.strip().startswith('\\caption')
                        or line.strip().startswith('\\begin')):
                    continue
                cleaned = self._clean_row(line)
                if cleaned:
                    return self._fit_header(self._skip_cell(cleaned, skip_column),
                                            columns)
                break

        for index in range(limit):
            line = region[index]
            if '&' in line and not line.strip().startswith('\\multicolumn'):
                cleaned = self._clean_row(line)
                if cleaned:
                    return self._fit_header(self._skip_cell(cleaned, skip_column),
                                            columns)

        return self._fit_header(self._skip_cell(list(headers), skip_column),
                                columns)

    @classmethod
    def _clean_row(cls, line):
        """Ячейки строки шапки в виде «голого» текста."""
        raw_cells = cls._split_row_cells(line)
        cleaned = [cls._clean_header_cell(cell) for cell in raw_cells]
        if cleaned and all(cleaned):
            return cleaned
        return []

    @staticmethod
    def _block_info(tag_line):
        """Описание блока тега для сообщения в журнал."""
        if not tag_line.startswith(START_SETTINGS_TAG):
            return ''
        try:
            fb, ln = Manual._parse_start_tag(tag_line)
        except ValueError:
            return ''
        return f" ФБ: {fb}, функция: {ln}"

    @staticmethod
    def _skip_cell(cells, skip_column):
        """Убирает ячейку с номером skip_column (если он задан)."""
        if skip_column is None or not (0 <= skip_column < len(cells)):
            return list(cells)
        return list(cells[:skip_column]) + list(cells[skip_column + 1:])

    @staticmethod
    def _fit_header(cells, columns):
        """Приводит шапку к числу колонок таблицы."""
        if len(cells) == columns:
            return cells
        if len(cells) < columns:
            return cells + [''] * (columns - len(cells))
        return cells[:columns]

    @staticmethod
    def _table_regions(lines):
        """Границы таблиц: список пар (begin, end) индексов строк.

        Таблица начинается со строки \\startTable или \\begin{longtable} и
        заканчивается последней строкой \\stopTable или \\end{longtable} до
        начала следующей таблицы. Такой разбор убирает «лишние»
        \\end{longtable}, остающиеся от прежней вёрстки.
        """
        opens = []
        closes = []
        for index, line in enumerate(lines):
            if (Manual._RE_OPEN_TABLE.search(line)
                    or Manual._RE_OPEN_LONG.search(line)):
                opens.append(index)
            if (Manual._RE_CLOSE_TABLE.search(line)
                    or Manual._RE_CLOSE_LONG.search(line)):
                closes.append(index)

        regions = []
        position = 0
        while position < len(opens):
            begin = opens[position]
            after = [item for item in closes if item > begin]
            if not after:
                break

            first_close = after[0]
            next_open = next((item for item in opens if item > first_close),
                             len(lines))
            inside = [item for item in after if item < next_open]
            regions.append((begin, inside[-1]))

            # следующая таблица — та, что открывается после текущей
            position = next((k for k, item in enumerate(opens)
                             if item >= next_open), len(opens))

        return regions

    @staticmethod
    def _parse_start_table_macro(line):
        """Разбор \\startTable{Заголовок}{метка} → (Заголовок, метка)."""
        match = Manual._RE_OPEN_TABLE.search(line)
        if not match:
            return None, None

        arguments = []
        position = match.start() + len('\\startTable')
        for _ in range(2):
            while position < len(line) and line[position] in ' \t':
                position += 1
            if position >= len(line) or line[position] != '{':
                return None, None
            depth = 0
            scan = position
            while scan < len(line):
                if line[scan] == '{':
                    depth += 1
                elif line[scan] == '}':
                    depth -= 1
                    if depth == 0:
                        break
                scan += 1
            if scan >= len(line):
                return None, None
            arguments.append(line[position + 1:scan].strip())
            position = scan + 1

        return arguments[0], arguments[1]

    @staticmethod
    def _spec_lines(lines, begin, end):
        """Строки спецификации longtable (\\begin{longtable}{ ... })."""
        depth = 0
        started = False
        spec = []
        for index in range(begin, end + 1):
            line = lines[index]
            spec.append(line)
            for char in line:
                if char == '{':
                    depth += 1
                    started = True
                elif char == '}':
                    depth -= 1
            if started and depth <= 0:
                return spec
        return spec

    @staticmethod
    def _spec_text(spec_lines):
        """Текст спецификации — содержимое внешней пары скобок."""
        text = ''.join(spec_lines)
        match = re.search(r'\\begin\s*\{longtable\}\s*\{', text)
        if not match:
            return ''

        depth = 1
        start = match.end()
        position = start
        while position < len(text):
            if text[position] == '{':
                depth += 1
            elif text[position] == '}':
                depth -= 1
                if depth == 0:
                    break
            position += 1
        return text[start:position]

    @classmethod
    def _count_table_columns(cls, spec):
        """Число колонок в спецификации longtable.

        Принимает либо строку с \\begin{longtable}{...}, либо готовый
        текст спецификации.
        """
        text = spec
        if '\\begin' in spec:
            text = cls._spec_text([spec])
        elif not spec.strip():
            return None

        parts = []
        current = []
        inner = 0
        for char in text:
            if char == '{':
                inner += 1
            elif char == '}':
                inner -= 1
            if char == '|' and inner == 0:
                parts.append(''.join(current))
                current = []
            else:
                current.append(char)
        parts.append(''.join(current))

        columns = sum(1 for part in parts if part.strip())
        if columns > 1:
            return columns

        # Вертикальных линеек нет — считаем колонки по их ширинам
        widths = re.findall(r'm\{\s*[0-9.]+\s*cm\s*\}', text)
        return len(widths) or None

    @staticmethod
    def _column_widths(spec_lines):
        """Ширины колонок (в см) из строк спецификации."""
        return [float(value) for value in
                re.findall(r'm\{\s*([0-9.]+)\s*cm\s*\}', ''.join(spec_lines))]

    @staticmethod
    def _rewrite_column_widths(spec_lines, widths):
        """Записывает новые ширины колонок в строки спецификации."""
        pending = list(widths)

        def replace(match):
            if not pending:
                return match.group(0)
            return 'm{' + format(pending.pop(0), '.2f') + 'cm}'

        return [re.sub(r'm\{\s*[0-9.]+\s*cm\s*\}', replace, line)
                for line in spec_lines]

    @classmethod
    def _available_text_width(cls, lines, landscape=None):
        """Ширина полосы набора (в см) по геометрии файла.

        Учитываются \\areaset (ширина листа) и \\newgeometry (поля).
        Если геометрия не задана в файле — берётся A4 с полями 22/10 мм.
        """
        # Лист: A4, в альбомной ориентации — 297 мм по ширине
        if landscape is None:
            landscape = any(re.search(r'\\begin\s*\{landscape\}', line)
                            for line in lines)
        page_cm = 29.7 if landscape else 21.0
        left_cm = 2.2
        right_cm = 1.0
        areaset_width = None

        for line in lines:
            # \areaset{<высота>}{<ширина>} — размер области набора
            match = re.search(
                r'\\areaset\s*\{([0-9.]+)\s*mm\}\s*\{([0-9.]+)\s*mm\}', line)
            if match:
                areaset_width = float(match.group(2)) / 10.0
            for command in (r'\\newgeometry', r'\\geometry'):
                match = re.search(command + r'\s*\{', line)
                if not match:
                    continue
                body = line[match.end():]
                body = body[:body.find('}')] if '}' in body else body
                left = re.search(r'left\s*=\s*([0-9.]+)\s*mm', body)
                right = re.search(r'right\s*=\s*([0-9.]+)\s*mm', body)
                if left:
                    left_cm = float(left.group(1)) / 10.0
                if right:
                    right_cm = float(right.group(1)) / 10.0
                areaset_width = None

        if areaset_width is not None:
            width = areaset_width
        else:
            width = page_cm - left_cm - right_cm
        return round(width, 3) if width > 0 else 17.8

    @classmethod
    def _table_width(cls, spec_lines, columns, tabcolsep):
        """Полная ширина таблицы (в см) по спецификации и отступам."""
        widths = cls._column_widths(spec_lines)
        if not widths:
            return None
        sep_cm = tabcolsep * 0.0353
        # вертикальных линеек в таблицах нет
        rules_cm = 0.0
        return round(sum(widths) + 2 * sep_cm * columns + rules_cm, 3)

    @classmethod
    def _fit_table_width(cls, spec_lines, columns, tabcolsep, available_cm,
                        stretch=None):
        """Подгоняет таблицу под полосу набора.

        Сначала уменьшается отступ между колонками, затем при
        необходимости пропорционально уменьшаются ширины колонок.

        При ``stretch`` = False ширины из спецификации не трогаются:
        таблица занимает столько места, сколько задано, и не выходит
        за полосу набора.

        Возвращает (строки спецификации, отступ в pt).
        """
        if stretch is None:
            stretch = FILL_PAGE_WIDTH
        widths = cls._column_widths(spec_lines)
        if not widths or not available_cm:
            return spec_lines, tabcolsep

        rules_cm = 0.0
        current = sum(widths)
        best = None

        # Отступ между колонками уменьшаем, пока таблица не поместится
        step = float(tabcolsep)
        while step >= cls.TABLE_TABCOLSEP_MIN - 1e-9:
            target = (available_cm - 2 * step * 0.0353 * columns - rules_cm
                      - cls.WIDTH_TOLERANCE)
            if target >= current:
                if not stretch:
                    # Ширины заданы явно — оставляем как есть
                    return spec_lines, round(step, 1)
                # Свободное место есть — растягиваем таблицу на всю полосу
                new_widths = cls._stretch_widths(widths, target)
                Logger.info(f"Ширина таблицы подогнана под полосу: "
                            f"{current:.2f} -> {sum(new_widths):.2f} см "
                            f"(полоса {available_cm} см)")
                return (cls._rewrite_column_widths(spec_lines, new_widths),
                        round(step, 1))
            if target >= columns * cls.TABLE_COLUMN_MIN:
                # Колонки ещё можно ужать — запоминаем вариант
                best = (round(step, 1), cls._shrink_widths(widths, target))
            step -= 0.5

        if best is not None:
            new_widths = best[1]
            Logger.info(f"Ширина таблицы уменьшена: {current:.2f} -> "
                        f"{sum(new_widths):.2f} см (полоса {available_cm} см)")
            return cls._rewrite_column_widths(spec_lines, new_widths), best[0]

        # Даже минимального отступа не хватает — сжимаем колонки
        sep = cls.TABLE_TABCOLSEP_MIN
        target = (available_cm - 2 * sep * 0.0353 * columns - rules_cm
                  - cls.WIDTH_TOLERANCE)
        new_widths = cls._shrink_widths(widths, target)
        return cls._rewrite_column_widths(spec_lines, new_widths), sep

    _RE_SPEC_COLUMN = re.compile(
        r'(?:>\{[^{}]*\})?(?:[pmb]\{[^{}]*\}|[lcr]|X)')

    @classmethod
    def _spec_columns(cls, text):
        """Границы колонок в тексте спецификации longtable."""
        return [(match.start(), match.end())
                for match in cls._RE_SPEC_COLUMN.finditer(text)]

    @classmethod
    def _remove_column_from_spec(cls, spec_lines, index):
        """Убирает колонку с номером index (с нуля) из спецификации.

        Возвращает новые строки спецификации.
        """
        text = ''.join(spec_lines)
        inner = cls._spec_text(spec_lines)
        offset = text.find(inner)
        if not inner or offset < 0:
            return spec_lines

        columns = cls._spec_columns(inner)
        if not (0 <= index < len(columns)):
            return spec_lines

        start, end = columns[index]
        start += offset
        end += offset
        # разделитель между колонками убираем вместе с колонкой
        while end < len(text) and text[end] == '|':
            end += 1
        while start > 0 and text[start - 1] == '|':
            start -= 1

        new_text = text[:start] + text[end:]
        return [line for line in new_text.splitlines(True) if line.strip()]

    @staticmethod
    def _strip_vertical_rules(spec_lines):
        """Убирает вертикальные линии из спецификации longtable."""
        return [line.replace('|', '') for line in spec_lines]

    @staticmethod
    def _fit_sum(result, target):
        """Округляет ширины до сотых и подгоняет сумму под target.

        Иначе округление даёт расхождение в 0.01 см и при повторной
        обработке ширины «плывут».
        """
        result = [round(value, 2) for value in result]
        delta = round(target - sum(result), 2)
        if delta and result:
            result[-1] = round(result[-1] + delta, 2)
        return result

    @classmethod
    def _stretch_widths(cls, widths, target):
        """Растягивает колонки до суммы target (см)."""
        current = sum(widths)
        if current <= 0 or target <= current:
            return cls._fit_sum(widths, target)
        factor = target / current
        return cls._fit_sum([value * factor for value in widths], target)

    @classmethod
    def _shrink_widths(cls, widths, free):
        """Уменьшает ширины колонок до суммы free (см).

        Узкие колонки не сжимаются ниже TABLE_COLUMN_MIN: уменьшение
        забирают в основном широкие колонки, иначе в узких не поместится
        ни слово заголовка, ни содержимое ячейки.
        """
        result = [float(value) for value in widths]
        if sum(result) <= free:
            return cls._fit_sum(result, free)

        # Сжимаем пропорционально: широкие колонки (с длинным текстом)
        # остаются широкими, узкие доходят до минимума
        factor = free / sum(result)
        result = [max(cls.TABLE_COLUMN_MIN, value * factor)
                  for value in result]

        # Если минимум не позволяет уложиться — добираем с широких колонок
        while sum(result) > free + 0.01:
            index = max(range(len(result)), key=lambda i: result[i])
            excess = sum(result) - free
            room = result[index] - cls.TABLE_COLUMN_MIN
            if room <= 0:
                break
            result[index] -= min(excess, room)

        return cls._fit_sum(result, free)

    def _rebuild_region(self, lines, begin, end, blocks, build_body, headers,
                        default_spec, available_cm, use_default_spec=False,
                        skip_column=None, skip_header=None,
                        use_default_headers=False, stretch=None):
        """Пересобирает таблицу приложения в стиле latex_table_format.tex.

        Возвращает новые строки таблицы либо None, если пересборка не
        требуется.
        """
        region = lines[begin:end + 1]
        first = region[0]

        if self._RE_OPEN_TABLE.search(first):
            # Таблица задана макросами \startTable ... \stopTable
            caption_text, label = self._parse_start_table_macro(first)
            spec_lines = ['\\begin{longtable}{' + default_spec + '}\n']
            caption_line = None
            if caption_text is not None:
                caption_line = ('\\caption{' + caption_text
                                + r'\hfill\vspace{-0.5\baselineskip}}'
                                + ('\\label{' + label + '}' if label else '')
                                + '\\\\' + '\n')
        else:
            # Таблица задана явным окружением longtable
            spec_lines = self._spec_lines(region, 0, len(region) - 1)
            caption_line = None
            label = None
            for line in region:
                if _RE_CAPTION.search(line):
                    caption_line = line
                    label = self._extract_label([line])
                    break

        spec = self._spec_text(spec_lines)
        columns = self._count_table_columns(spec) or len(headers)

        if use_default_spec and columns == len(headers):
            # Ширины колонок задаём сами — они одинаковы для всех таблиц
            spec_lines = ['\\begin{longtable}{' + default_spec + '}\n']
            columns = len(headers)

        skip_effective = self._skip_is_present(region, skip_column, skip_header)
        if skip_effective and 0 <= skip_column < columns:
            # Столбец не выводится — убираем его из спецификации
            spec_lines = self._remove_column_from_spec(spec_lines, skip_column)
            columns -= 1
        # Свои заголовки содержат и скрываемый столбец — убираем его всегда,
        # авторскую шапку — только если столбец ещё есть в файле
        if use_default_headers:
            header_skip = skip_column
        else:
            header_skip = skip_column if skip_effective else None

        header_cells = self._header_cells(region, headers, columns, header_skip,
                                          use_default_headers)

        # Ширина колонок и отступы — чтобы таблица не выходила за полосу
        tabcolsep = self._current_tabcolsep(lines, begin, end)
        spec_lines, tabcolsep = self._fit_table_width(spec_lines, columns,
                                                      tabcolsep, available_cm,
                                                      stretch)
        # вертикальные линии в таблицах не рисуем
        spec_lines = self._strip_vertical_rules(spec_lines)

        rebuilt = self._build_region(region, blocks, build_body, headers,
                                     spec_lines, caption_line, label,
                                     header_cells, columns, skip_column)
        return rebuilt, tabcolsep

    def _current_tabcolsep(self, lines, begin, end):
        """Значение \\tabcolsep, заданное в регионе или перед ним."""
        indexes = (list(range(begin, end + 1))
                   + list(range(max(begin - 10, 0), begin)))
        for index in indexes:
            match = self._RE_TABCOLSEP.search(lines[index])
            if match:
                return float(match.group(2))
        return TABLE_TABCOLSEP

    def _build_region(self, region, blocks, build_body, headers, spec_lines,
                      caption_line, label, header_cells, columns,
                      skip_column=None):
        """Собирает таблицу: шапка, повтор шапки, колонтитулы и данные."""
        result = list(spec_lines)

        if caption_line:
            result.append(caption_line)

        result.append('\\toprule\n')
        result.append(self._build_header_row(header_cells))
        result.append('\\midrule\n')
        result.append('\\endfirsthead\n')

        # Подпись «Продолжение таблицы»: авторскую сохраняем, если в ней
        # уже есть ссылка на метку, иначе строим заново
        continuation = None
        for line in region:
            if _RE_CAPTION_STAR.search(line):
                continuation = line
                break
        if continuation is not None and '\\ref{' not in continuation:
            continuation = None
        result.append(continuation if continuation
                      else self._build_continuation_caption(label))
        result.append('\\midrule\n')
        result.append(self._build_header_row(header_cells))
        result.append('\\midrule\n')
        result.append('\\endhead\n')
        # Нижнего колонтитула «Продолжение на следующей странице» нет:
        # он повторялся на каждой странице и занимал строку
        result.append('\\bottomrule\n')
        result.append('\\endlastfoot\n')

        for start, end in blocks:
            tag_line = region[start]
            end_line = region[end]
            body = build_body(tag_line, columns, skip_column)
            if body is None:
                # Данных нет — старые строки оставляем как есть
                result.append(tag_line)
                result.extend(region[start + 1:end])
                result.append(end_line)
                continue

            rows = self._fit_body(body, columns)
            info = self._block_info(tag_line)
            if rows != region[start + 1:end]:
                Logger.info("Контент отличается - будет обновлён." + info)
            else:
                Logger.info("Контент не изменился - пропускаем обновление."
                            + info)

            result.append(tag_line)
            result.extend(rows)
            result.append(end_line)

        result.append('\\end{longtable}\n')
        return result

    def _fill_loose_tags(self, lines, tag_start, tag_end, build_body,
                         default_columns=None, skip_column=None):
        """Теги вне таблиц: меняем только содержимое между ними."""
        regions = self._table_regions(lines)
        blocks = self._tag_blocks(lines, tag_start, tag_end)

        loose = []
        for start, end in blocks:
            if any(begin <= start <= item for begin, item in regions):
                continue
            loose.append((start, end))

        if not loose:
            return lines

        result = list(lines)
        for start, end in reversed(loose):
            body = build_body(result[start], default_columns, skip_column)
            if body is None:
                continue
            result[start + 1:end] = self._fit_body(body, default_columns)

        return result

    @staticmethod
    def _is_typography_line(line):
        """Строка с параметрами вёрстки таблицы."""
        stripped = line.strip()
        if stripped == '\\small':
            return True
        return bool(re.match(r'\\(setlength\s*\{\\extrarowheight\}'
                             r'|renewcommand\s*\{\\arraystretch\}'
                             r'|setlength\s*\{\\tabcolsep\})\s*\{', stripped))

    @classmethod
    def _typography_for(cls, lines, begin, end, tabcolsep=None):
        """Параметры вёрстки вокруг таблицы (\\small, tabcolsep и др.).

        Параметры задаются рядом с таблицей: старые значения, стоящие
        непосредственно перед ней, убираются, чтобы не дублировались.
        """
        value = float(tabcolsep) if tabcolsep is not None else TABLE_TABCOLSEP

        prefix = ['\\small\n',
                  '\\setlength{\\extrarowheight}{' + TABLE_EXTRAROWHEIGHT + '}\n',
                  '\\renewcommand{\\arraystretch}{' + TABLE_ARRAYSTRETCH + '}\n',
                  '\\setlength{\\tabcolsep}{' + format(value, '.1f') + 'pt}\n']

        suffix = ['\\normalsize\n',
                  '\\setlength{\\extrarowheight}{0.0cm}\n',
                  '\\renewcommand{\\arraystretch}{1.0}\n']

        return prefix, suffix

    # ------------------------------------------------------------ сокращения

    def renew_abbrs(self):
        path_to = Path(self.path_to_latex_desc) / '_manual_latex' / 'general.pdf'
        Logger.info(str(path_to))
        return start_abbr(path_to)

    def renew_abbrs_ru(self):
        if not self.path_to_ru_desc:
            Logger.error("Пустой путь к pdf с уставками!")
            return 1
        path_to = Path(self.path_to_ru_desc)
        Logger.info(str(path_to))
        start_abbr(path_to)
        return 0
