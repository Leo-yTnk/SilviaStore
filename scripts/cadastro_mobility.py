# Versão 5.0.10
"""SilviaStore - Cadastro no Mobility, adaptado para Python 3.4.4 (32 bits).
Dependencias: openpyxl 2.5.14, jdcal 1.4.1, et_xmlfile 1.0.1,
pywinauto 0.6.8, six 1.12.0, comtypes 1.1.7 e pywin32 221 (32 bits).
Execute com C:\\Python34\\python.exe cadastro_mobility.py
Modo manual por padrão. O modo automático requer autorização para o lote.
Calibre o perfil local antes de iniciar. Teste em ambiente seguro.
"""

import argparse
import csv
import ctypes
import hashlib
import io
import json
import os
import re
import shutil
import struct
import sys
import traceback
import tempfile
import time
import unicodedata
import uuid
import webbrowser
from bisect import bisect_right
from contextlib import contextmanager
from ctypes import wintypes
from decimal import Decimal
from pathlib import Path
from collections import OrderedDict
from threading import Event, Thread

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.comments import Comment
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo
except ImportError as error:
    EXCEL_ERROR = str(error)
else:
    EXCEL_ERROR = None


FIELDS = OrderedDict([
    ('codigo_barras', ('Código de barras *', 22)),
    ('descricao', ('Descrição (novo)', 38)),
    ('quantidade', ('Quantidade comprada *', 25)),
    ('grupo', ('Grupo (código ou nome)', 30)),
    ('compra', ('Custo com impostos *', 24)),
    ('venda', ('Preço de venda *', 22)),
    ('ncm', ('NCM (novo)', 16)),
])
HEADERS = tuple(label for label, width in FIELDS.values())
LEGACY_HEADERS = tuple('Grupo (novo)' if key == 'grupo' else FIELDS[key][0] for key in FIELDS)
CODE_ONLY_HEADERS = tuple('Código do grupo (novo)' if key == 'grupo' else FIELDS[key][0] for key in FIELDS)
PRODUCT_HEADERS = (HEADERS, LEGACY_HEADERS, CODE_ONLY_HEADERS)
STATUS_HEADER = 'Confirmado no Mobility?'
BARCODE_TEXT_ERROR = 'Código de barras: cole a sequência original em uma célula formatada como Texto.'
PENDING, CHECK_SAVE, CONFIRMED = 'Não', 'A conferir', 'Sim'
NCM_SOURCE = 'https://portalunico.siscomex.gov.br/classif/api/publico/nomenclatura/download/json'
NCM_HELP = ('https://www.gov.br/receitafederal/pt-br/assuntos/aduana-e-comercio-exterior/'
            'classificacao-fiscal-de-mercadorias/download-ncm-nomenclatura-comum-do-mercosul')
NCM_STARTER = (
    ('39241000', 'Utensílios de mesa ou de cozinha, de plástico'),
    ('39249000', 'Outros artigos domésticos, de higiene ou de toucador, de plástico'),
    ('69111010', 'Conjuntos para serviço de mesa ou de cozinha, de porcelana'),
    ('69111090', 'Outros artigos para serviço de mesa ou de cozinha, de porcelana'),
    ('69120000', 'Louça e outros artigos domésticos, de cerâmica, exceto porcelana'),
    ('95051000', 'Artigos para festas de Natal'),
)


def read_ncm_reference(path, label=None):
    with path.open('r', encoding='utf-8-sig') as source:
        document = json.load(source)
    entries = document.get('Nomenclaturas') if isinstance(document, dict) else None
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise ValueError('Selecione o JSON da tabela vigente baixado do Classif.')
    hierarchy, codes = {}, set()
    for entry in entries:
        label = entry.get('Codigo')
        description = entry.get('Descricao')
        if not isinstance(label, str) or not isinstance(description, str):
            continue
        code = label.replace('.', '')
        description = ' '.join(description.lstrip('- ').split())
        if description and re.fullmatch(r'[0-9]{2,8}', code):
            hierarchy[code] = description
            if len(code) == 8:
                codes.add(code)
    if not codes:
        raise ValueError('O arquivo não contém códigos NCM de oito dígitos.')
    rows = []
    for code in sorted(codes):
        context = [hierarchy[prefix] for length in (4, 5, 6, 7, 8)
                   for prefix in (code[:length],) if prefix in hierarchy]
        rows.append((code, ' / '.join(OrderedDict.fromkeys(context))))
    date = document.get('Data_Ultima_Atualizacao') or document.get('Data_Ultima_Alteracao')
    note = 'Classif · {}'.format(date) if date else 'Classif · arquivo {}'.format(label or path.name)
    return rows, note


def ncm_reference():
    for snapshot in (ncm_cache(), Path(__file__).with_name('ncm-classif.json')):
        if snapshot.is_file():
            return read_ncm_reference(snapshot)
    return NCM_STARTER, 'Seleção de referência para a loja · consulte a tabela vigente no Classif'


def ncm_cache():
    local = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return Path(local) / 'SilviaStore' / 'Mobility' / 'ncm-classif.json'


def import_ncm_reference(path):
    cache = ncm_cache()
    os.makedirs(str(cache.parent), exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='wb', dir=str(cache.parent), delete=False) as pending:
        temporary = Path(pending.name)
    try:
        shutil.copyfile(str(path), str(temporary))
        reference = read_ncm_reference(temporary, cache.name)
        os.replace(str(temporary), str(cache))
        return reference
    finally:
        if temporary.is_file():
            temporary.unlink()


def search_key(value):
    ascii_text = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii')
    return ascii_text.lower()


def template(path, rows=(), reference=None, validate=False, report_notes=None, before_rows=()):
    if EXCEL_ERROR is not None:
        raise RuntimeError('Dependencia Excel indisponivel: ' + EXCEL_ERROR)
    book = Workbook()
    sheet = book.active
    sheet.title = 'Produtos'
    headers = HEADERS if report_notes is None else HEADERS + (STATUS_HEADER, 'Estoque no Mobility', 'Reversão')
    sheet.append(headers)
    sheet.freeze_panes = 'A2'
    last_row = max(101, len(rows) + 1)
    for row in rows:
        sheet.append(tuple(row))
        cells = sheet[sheet.max_row]
        if isinstance(row[0], str) and cells[0].value != row[0]:
            raise ValueError('Linha {}: o código de barras não cabe por inteiro em uma célula do Excel.'.format(
                sheet.max_row))
        for cell in cells:
            if isinstance(cell.value, str):
                cell.data_type = 's'
    for index, (field, (_, width)) in enumerate(FIELDS.items(), 1):
        column = sheet.column_dimensions[get_column_letter(index)]
        column.width = width
        column.number_format = {'compra': '0.00', 'venda': '0.00', 'quantidade': '0'}.get(field, '@')
        for row in range(2, last_row + 1):
            cell = sheet.cell(row, index)
            cell.number_format = column.number_format
    if report_notes is not None:
        sheet.column_dimensions['H'].width = 27
        sheet.column_dimensions['I'].width = 23
        sheet.column_dimensions['J'].width = 24
        for row, note in enumerate(report_notes, 2):
            if note:
                sheet.cell(row, len(FIELDS) + 1).comment = Comment(note, 'SilviaStore')
            quantity = sheet.cell(row, 3)
            if isinstance(quantity.value, Decimal) and quantity.value % 1:
                quantity.number_format = '0.#########'
    table = Table(displayName='CadastroProdutos',
                  ref='A1:{}{}'.format(get_column_letter(len(headers)), last_row))
    table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    sheet.add_table(table)
    if report_notes is not None:
        previous = book.copy_worksheet(sheet)
        previous.title = 'Dados anteriores'
        previous.freeze_panes = 'A2'
        previous['H1'] = 'Situação antes do lote'
        for row, values in enumerate(before_rows, 2):
            for column, value in enumerate(values, 1):
                cell = previous.cell(row, column)
                cell.value = value
                cell.comment = None
                if isinstance(value, str):
                    cell.data_type = 's'
        previous_table = Table(displayName='DadosAnteriores', ref=table.ref)
        previous_table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
        previous.add_table(previous_table)
    if validate:
        scan_batch(book)
    ncm = book.create_sheet('Referência NCM')
    ncm.append(('Referência de NCM',))
    entries, note = reference if reference is not None else ncm_reference()
    ncm.append((note,))
    ncm.append(('Consultar fonte oficial',))
    ncm['A3'].hyperlink = NCM_HELP
    ncm['A3'].style = 'Hyperlink'
    ncm.append(('NCM', 'Descrição para consulta'))
    for code, description in entries:
        ncm.append((code, description))
        ncm.cell(ncm.max_row, 1).number_format = '@'
        ncm.cell(ncm.max_row, 2).data_type = 's'
    ncm.column_dimensions['A'].width = 27
    ncm.column_dimensions['B'].width = 98
    ncm.merge_cells('A1:B1')
    ncm.merge_cells('A2:B2')
    ncm.freeze_panes = 'B5'
    lookup = Table(displayName='ReferenciaNCM', ref='A4:B{}'.format(ncm.max_row))
    lookup.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ncm.add_table(lookup)
    with path.open('xb') as output:
        try:
            book.save(output)
        except Exception:
            output.close()
            path.unlink()
            raise


def editor_rows(path, preview_only=False):
    if EXCEL_ERROR is not None:
        raise RuntimeError('Dependência Excel indisponível: ' + EXCEL_ERROR)
    with path.open('rb') as source:
        book = load_workbook(source, read_only=True, keep_links=False)
        try:
            if 'Produtos' not in book.sheetnames:
                raise ValueError('Use a aba Produtos do modelo.')
            rows = book['Produtos'].iter_rows()
            header = tuple(cell.value for cell in next(rows, ()))
            if header[:len(FIELDS)] not in PRODUCT_HEADERS:
                raise ValueError('Os cabeçalhos devem corresponder ao modelo, na mesma ordem.')
            if header.count(STATUS_HEADER) > 1:
                raise ValueError('Mantenha somente uma coluna "{}".'.format(STATUS_HEADER))
            status = header.index(STATUS_HEADER) if STATUS_HEADER in header else None
            if not preview_only:
                if prior_logs(path):
                    raise ValueError('Há relatórios deste arquivo. Abra pelo botão Abrir Excel.')
                try:
                    batch = scan_batch(book)
                except ValueError:
                    batch = None
                if batch is not None and batch_log(batch).is_file():
                    raise ValueError('Já existe histórico deste lote. Abra pelo botão Abrir Excel.')
            result = []
            for line, cells in enumerate(rows, 2):
                if not cells:
                    continue
                values = tuple('' if cell.value is None else str(cell.value)
                               for cell in cells[:len(FIELDS)])
                if not any(values):
                    continue
                mark = cells[status].value if status is not None else None
                if preview_only:
                    result.append((line,) + values + ('' if mark is None else str(mark),))
                    continue
                barcode = cells[0].value
                if barcode is not None and not isinstance(barcode, str):
                    raise ValueError('Linha {}: {}'.format(line, BARCODE_TEXT_ERROR))
                if mark not in (None, '', PENDING):
                    raise ValueError('Linha {} já registrada ou a conferir. Abra pelo botão Abrir Excel.'.format(line))
                if any(cell.data_type in ('f', 'e') for cell in cells[:len(FIELDS)]):
                    raise ValueError('Linha {}: substitua fórmulas e erros por valores.'.format(line))
                result.append(values)
            return result
        finally:
            book.close()


def price(value, field):
    if value is None:
        raise ValueError('{}: preencha o preço'.format(field))
    value = str(value).strip()
    if re.fullmatch(r'\d{1,9}(?:[.,]\d{1,2})?', value, re.ASCII) is None:
        raise ValueError('{}: informe um valor com até duas casas decimais e sem separador de milhar'.format(field))
    amount = Decimal(value.replace(',', '.'))
    if field == 'venda' and not amount:
        raise ValueError('venda: informe um preço maior que zero')
    return format(amount, '.2f').replace('.', ',')


def product(values):
    item = OrderedDict(zip(FIELDS, values))
    for field in ('descricao', 'grupo', 'ncm', 'codigo_barras'):
        value = item[field]
        if field == 'grupo' and type(value) in (int, float):
            if 0 <= value <= 999999999999999 and int(value) == value:
                value = str(int(value))
        if value is not None and not isinstance(value, str):
            if field == 'codigo_barras':
                raise ValueError(BARCODE_TEXT_ERROR)
            raise ValueError('{}: cole como texto'.format(field))
        item[field] = ' '.join((value or '').split()).upper()
    if len(item['descricao']) > 60:
        raise ValueError('descrição: limite de 60 caracteres')
    if not re.fullmatch(r'[0-9]+', item['codigo_barras']):
        raise ValueError('Código de barras: informe apenas dígitos, em texto.')
    if item['ncm'] and not re.fullmatch(r'[0-9]{8}', item['ncm']):
        raise ValueError('NCM: informe oito dígitos em texto')
    quantity = item['quantidade']
    if not re.fullmatch(r'[0-9]{1,9}', str(quantity).strip()) or int(quantity) < 1:
        raise ValueError('quantidade comprada: informe um inteiro positivo')
    item['quantidade'] = str(int(quantity))
    for field in ('compra', 'venda'):
        item[field] = price(item[field], field)
    return item


class Batch(list):
    def __init__(self):
        list.__init__(self)
        self.marks = {}


def scan_batch(book):
    if 'Produtos' not in book.sheetnames:
        raise ValueError('Use a aba Produtos do modelo.')
    sheet = book['Produtos']
    header = next(sheet.iter_rows(min_row=1, max_row=1), ())
    headers = tuple(cell.value for cell in header)
    if headers[:len(FIELDS)] not in PRODUCT_HEADERS:
        raise ValueError('Os cabeçalhos devem corresponder ao modelo, na mesma ordem.')
    if headers.count(STATUS_HEADER) > 1:
        raise ValueError('Mantenha somente uma coluna "{}".'.format(STATUS_HEADER))
    status_column = headers.index(STATUS_HEADER) + 1 if STATUS_HEADER in headers else None
    rows = sheet.iter_rows(min_row=2, max_col=status_column or len(FIELDS))
    batch, errors, seen = Batch(), [], {}
    for line, cells in enumerate(rows, 2):
        if not cells:
            continue
        fields = cells[:len(FIELDS)]
        values = [cell.value for cell in fields]
        if all(value is None or isinstance(value, str) and not value.strip() for value in values):
            continue
        try:
            if any(cell.data_type in ('f', 'e') for cell in fields):
                raise ValueError('substitua fórmulas e erros por valores')
            mark = None
            if status_column is not None:
                cell = cells[status_column - 1]
                mark = cell.value.strip() if isinstance(cell.value, str) else cell.value
                if cell.data_type in ('f', 'e') or mark not in (None, '', PENDING, CHECK_SAVE, CONFIRMED):
                    raise ValueError('{} escolha Não, A conferir ou Sim.'.format(STATUS_HEADER))
            item = product(values)
            # The Mobility form can pad codes, so these rows could target the same product.
            code = item['codigo_barras'].lstrip('0')
            if code in seen:
                raise ValueError('código de barras repetido na linha {}'.format(seen[code]))
            seen[code] = line
            batch.append((line, item))
            batch.marks[line] = mark or None
        except ValueError as error:
            errors.append('Linha {}: {}'.format(line, error))
    if errors:
        raise ValueError('\n'.join(errors))
    if not batch:
        raise ValueError('Nenhum produto preenchido.')
    return batch


def read_batch(path):
    if EXCEL_ERROR is not None:
        raise RuntimeError('Dependencia Excel indisponivel: ' + EXCEL_ERROR)
    with path.open('rb') as source:
        book = load_workbook(source, read_only=True, keep_links=False)
        try:
            return scan_batch(book)
        finally:
            book.close()


def preview(batch):
    labels = ('Linha',) + HEADERS + ('Status do lote',)
    history = batch_history(batch_log(batch), batch)
    rows = [labels] + [(str(line),) + tuple(item.values()) +
                      (effective_mark(batch, history, line, item),) for line, item in batch]
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        print('  '.join(value.ljust(width) for value, width in zip(row, widths)))
    print('\n{} produto(s) válidos.'.format(len(batch)))


def record(journal, line, item, status, **details):
    event = {'linha': line, 'codigo_barras': item['codigo_barras'], 'status': status}
    event.update(details)
    print(json.dumps(event, ensure_ascii=False), file=journal)
    journal.flush()
    os.fsync(journal.fileno())


def review_text(item, result):
    lines = ['Código: {} ({})'.format(item['codigo_barras'], result['tipo']),
             'Descrição: {}'.format(result['descricao_etiqueta']),
             'Quantidade comprada: {}'.format(item['quantidade']),
             'Estoque: {} → {} (+{})'.format(result['estoque_anterior'] or 'novo',
                                              result['estoque_enviado'], item['quantidade']),
             'Preço de custo com impostos: R$ {}'.format(item['compra']),
             'Preço de venda: R$ {}'.format(item['venda'])]
    if result['tipo'] == 'novo':
        code = result['codigo_grupo']
        name = result.get('nome_grupo')
        group = '{} — {}'.format(code, name) if name else code
        lines.extend(('Grupo: {}'.format(group), 'NCM: {}'.format(item['ncm'])))
    return '\n'.join(lines)


def planned_review_text(line, item):
    lines = ['Próximo produto · linha {}'.format(line),
             'Descrição informada: {}'.format(item['descricao'] or 'manter a do cadastro'),
             'Código: {}'.format(item['codigo_barras']),
             'Quantidade a adicionar ao estoque: {}'.format(item['quantidade']),
             'Custo com impostos: R$ {}  |  Venda: R$ {}'.format(item['compra'], item['venda'])]
    if item['grupo'] or item['ncm']:
        lines.append('Se for novo: grupo {}  |  NCM {}'.format(item['grupo'] or '—', item['ncm'] or '—'))
    return '\n'.join(lines)


def review_instructions():
    return ('Confira os valores e clique em Confirmar no Mobility. Feche o aviso de gravação, '
            'se aparecer, e volte aqui para clicar em Verificar gravação. '
            'Para interromper, use Parar lote.')


def prior_logs(excel):
    base = excel.with_suffix('.mobility.jsonl')
    logs = [base] if base.is_file() else []
    logs.extend(sorted(excel.parent.glob(excel.stem + '.mobility.*.jsonl')))
    return logs


def batch_log(batch):
    local = os.environ.get('LOCALAPPDATA')
    folder = Path(local or os.path.expanduser('~'))
    rows = sorted(tuple(item[key] for key in FIELDS) for _, item in batch)
    payload = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
    digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()
    return folder / 'SilviaStore' / 'Mobility' / (digest + '.jsonl')


@contextmanager
def file_lock(path, busy_message):
    with path.open('a+b') as lock:
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError(busy_message)
        yield


def batch_history(log, batch, reasons=None, events=None):
    if not log.is_file():
        return {}
    expected = {item['codigo_barras'] for _, item in batch}
    states = {}
    allowed = {'em_andamento', 'em_revisao', 'confirmacao_automatica_iniciada',
               'confirmacao_manual_iniciada', 'gravacao_a_conferir', 'interrompido_pelo_operador', 'interrompido',
               'liberado_para_retomar', 'confirmado', 'revertendo', 'revertido'}
    try:
        with log.open('r', encoding='utf-8') as source:
            for line in source:
                if not line.endswith('\n'):
                    raise ValueError('Registro incompleto.')
                event = json.loads(line)
                code, status = event['codigo_barras'], event['status']
                if code not in expected or status not in allowed:
                    raise ValueError('Evento desconhecido.')
                states[code] = status
                if reasons is not None:
                    reasons[code] = event.get('motivo')
                if events is not None:
                    events[code] = event
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError('O histórico do lote precisa ser conferido antes de continuar.') from error
    return states


UNCERTAIN = {'em_revisao', 'confirmacao_automatica_iniciada',
             'confirmacao_manual_iniciada', 'gravacao_a_conferir'}


def effective_mark(batch, history, line, item):
    local = history.get(item['codigo_barras'])
    excel = batch.marks[line]
    if local in ('confirmado', 'revertido', 'revertendo'):
        return CONFIRMED
    if local in UNCERTAIN:
        return CHECK_SAVE
    if excel == CONFIRMED and local != 'liberado_para_retomar':
        return CONFIRMED
    # A marca da planilha antiga só inicia a conferência se ainda não houver histórico local.
    if local is None and excel == CHECK_SAVE:
        return CHECK_SAVE
    return PENDING


def export_batch_report(batch, reference=None):
    log = batch_log(batch)
    target = log.with_suffix('.xlsx')
    rows, notes, before_rows = [], [], []
    with batch_lock(log):
        events = {}
        history = batch_history(log, batch, events=events)
        for line, original in batch:
            code = original['codigo_barras']
            mark = effective_mark(batch, history, line, original)
            event = events.get(code, {})
            item = dict(original)
            note = event.get('motivo') or ''
            snapshot = event.get('dados_anteriores') or {}
            before_stock = snapshot.get('estoque', event.get('estoque_anterior'))
            before_status = 'Leitura indisponível'
            if snapshot:
                before_status = 'Já cadastrado' if snapshot['existe'] else 'Ainda não cadastrado'
            before_rows.append((code, snapshot.get('descricao'), None, snapshot.get('grupo'),
                                number(snapshot['compra']) if snapshot.get('compra') else None,
                                number(snapshot['venda']) if snapshot.get('venda') else None,
                                snapshot.get('ncm'), before_status,
                                number(before_stock) if before_stock else None, None))
            if event.get('status') in ('confirmado', 'revertendo', 'revertido'):
                for field, key in (('descricao', 'descricao_etiqueta'), ('grupo', 'codigo_grupo'),
                                   ('ncm', 'ncm'), ('compra', 'compra'), ('venda', 'venda'),
                                   ('quantidade', 'quantidade_apurada')):
                    if key in event:
                        item[field] = event[key]
                if 'quantidade_apurada' in event and item['quantidade'] is None:
                    note = note or 'Quantidade não apurada porque o saldo anterior estava indisponível.'
                if event.get('verificacao') == 'releitura':
                    note = note or 'Gravação conferida no Mobility. Estoque final: {}.'.format(
                        event.get('estoque_enviado', 'não disponível'))
                elif event.get('verificacao') == 'retorno_a_busca':
                    note = note or ('O Mobility voltou à busca após Confirmar. '
                                    'Os valores foram lidos na ficha antes da gravação.')
            elif mark == CONFIRMED:
                note = 'Confirmação herdada do Excel. Valores mantidos da planilha de origem.'
            if 'descricao_etiqueta' not in event and mark == CONFIRMED and event.get('status') == 'confirmado':
                note = ('{}\nCampos sem releitura mantidos da planilha de origem.'.format(note)).strip()
            for field in ('quantidade', 'compra', 'venda'):
                if item[field] is not None:
                    item[field] = number(str(item[field]))
            rollback_status = event.get('status')
            if rollback_status in ('revertendo', 'revertido'):
                note = '{}\n{}'.format(note, event.get('motivo_reversao', '')).strip()
            saved_stock = event.get('estoque_enviado')
            rows.append(tuple(item[field] for field in FIELDS) +
                        (mark, number(saved_stock) if saved_stock else None,
                         {'revertido': 'Revertido', 'revertendo': 'A conferir'}.get(rollback_status)))
            notes.append(note)
        with tempfile.TemporaryDirectory(dir=str(target.parent)) as directory:
            draft = Path(directory) / 'relatorio.xlsx'
            template(draft, rows, reference=reference, report_notes=notes, before_rows=before_rows)
            os.replace(str(draft), str(target))
    return target


ROLLBACK_FIELDS = {'descricao': 'descricao_etiqueta', 'estoque': 'estoque_enviado',
                   'grupo': 'codigo_grupo', 'compra': 'compra', 'venda': 'venda', 'ncm': 'ncm'}


def revert_batch(batch, config, stop_event):
    log = batch_log(batch)
    with batch_lock(log):
        events = {}
        history = batch_history(log, batch, events=events)
        if any(effective_mark(batch, history, line, item) == CHECK_SAVE for line, item in batch):
            raise ValueError('Confira as gravações pendentes antes de reverter o lote.')
        candidates = [(line, item) for line, item in reversed(batch)
                      if history.get(item['codigo_barras']) in ('confirmado', 'revertendo')]
        if not candidates:
            return 0, []
        profile = Profile(config)

        def check_stop():
            if stop_event.is_set():
                raise BatchStopped('Reversão interrompida. Confira a ficha aberta no Mobility.')

        profile.check_stop = check_stop
        check_stop()
        app = connect(profile.executable)
        reverted, pending = 0, []
        with log.open('a', encoding='utf-8') as journal:
            for line, item in candidates:
                if stop_event.is_set():
                    pending.append('Reversão interrompida.')
                    break
                code = item['codigo_barras']
                event = events[code]
                before = event.get('dados_anteriores')
                if not before or (before['existe'] and not all(key in event for key in ROLLBACK_FIELDS.values())):
                    pending.append('Linha {}: dados anteriores incompletos.'.format(line))
                    continue
                after = {field: event.get(key) for field, key in ROLLBACK_FIELDS.items()}
                details = {key: value for key, value in event.items()
                           if key not in ('linha', 'codigo_barras', 'status', 'motivo_reversao')}

                def before_change():
                    record(journal, line, item, 'revertendo',
                           motivo_reversao='Aguardando verificação da reversão no Mobility.', **details)

                try:
                    reason = profile.restore_product(app, code, before, after, before_change)
                except Exception as error:
                    pending.append('Linha {}: {}'.format(line, error))
                    break
                if reason:
                    record(journal, line, item, 'revertendo', motivo_reversao=reason, **details)
                    pending.append('Linha {}: {}'.format(line, reason))
                else:
                    record(journal, line, item, 'revertido',
                           motivo_reversao='Reversão verificada no Mobility.', **details)
                    reverted += 1
        return reverted, pending


def batch_lock(log):
    os.makedirs(str(log.parent), exist_ok=True)
    return file_lock(log.parent / 'cadastro.lock', 'Já há um lote do Mobility em execução neste usuário.')


def resolve_uncertain(batch, line, item, saved):
    log = batch_log(batch)
    with batch_lock(log):
        events = {}
        history = batch_history(log, batch, events=events)
        if effective_mark(batch, history, line, item) != CHECK_SAVE:
            raise ValueError('A linha não está mais a conferir. Atualize os resultados.')
        previous = events.get(item['codigo_barras'], {}).get('dados_anteriores')
        with log.open('a', encoding='utf-8') as journal:
            record(journal, line, item, 'confirmado' if saved else 'liberado_para_retomar',
                   dados_anteriores=previous, motivo=('Gravação confirmada pelo operador no Mobility.' if saved else
                           'Operador verificou no Mobility que a entrada não foi gravada.'))


class BatchStopped(Exception):
    pass


class ConfirmationPending(Exception):
    pass


class CorrectionRequested(Exception):
    pass


def run_batch(excel, batch, profile_path, review, report, notify=None,
              allow_existing_log=False, automatic=False, stop_event=None, resume=False,
              confirm_from_program=False, recover=None, pause_event=None):
    log = batch_log(batch)
    with batch_lock(log):
        current = read_batch(excel)
        if current != batch or current.marks != batch.marks:
            raise ValueError('Os dados do Excel mudaram. Abra novamente a planilha.')
        history = batch_history(log, batch)
        marks = [effective_mark(batch, history, line, item) for line, item in batch]
        if any(status in ('revertendo', 'revertido') for status in history.values()):
            raise ValueError('Este lote entrou em reversão. Use o relatório Excel para conferir o resultado.')
        if CHECK_SAVE in marks:
            raise ValueError('Há linhas a conferir. Verifique a gravação no Mobility e registre o resultado no app.')
        if history and not resume and PENDING in marks:
            raise ValueError('Este lote já foi iniciado. Use Retomar pendentes na interface.')
        if PENDING in marks and prior_logs(excel) and not allow_existing_log:
            raise ValueError('Confira os relatórios anteriores antes de repetir o lote.')
        return run_pending(batch, profile_path, review, report, notify,
                           automatic, stop_event, log, history,
                           confirm_from_program=confirm_from_program, recover=recover,
                           pause_event=pause_event)


def run_pending(batch, profile_path, review, report, notify,
                automatic, stop_event, log, history, confirm_from_program=False, recover=None,
                pause_event=None):
    def check_stop():
        if stop_event is not None and stop_event.is_set():
            raise BatchStopped('Parada solicitada. Confira a edição atual no Mobility.')

    check_stop()
    pending = [(line, item) for line, item in batch
               if effective_mark(batch, history, line, item) == PENDING]
    confirmed = len(batch) - len(pending)
    if not pending:
        return confirmed, log, True
    if isinstance(profile_path, dict):
        profile = Profile(profile_path)
    else:
        with profile_path.open('r', encoding='utf-8-sig') as source:
            profile = Profile(json.load(source))
    if profile.pilot and len(pending) != 1:
        raise ValueError('Primeiro teste: use um Excel com exatamente um produto.')
    profile.check_stop = check_stop
    app = connect(profile.executable)
    check_stop()
    profile.check_start(app)
    with log.open('a', encoding='utf-8') as journal:
        if notify is not None:
            notify('report', None, str(log))
        approved_line = None
        for index, (line, item) in enumerate(pending):
            approved = line == approved_line
            approved_line = None
            if stop_event is not None and stop_event.is_set():
                return confirmed, log, False

            def stage(message):
                report(line, message)

            def before_confirm():
                nonlocal confirmation_pending
                confirmation_pending = True
                record(journal, line, item, 'confirmacao_automatica_iniciada' if automatic
                       else 'confirmacao_manual_iniciada',
                       dados_anteriores=correction.get('dados_anteriores'))

            record(journal, line, item, 'em_andamento')
            if notify is not None:
                notify('line_start', line, 'Linha iniciada')
            confirmation_pending = False
            correction = {}
            try:
                form, result = profile.prepare(app, item, stage, correction, automatic=automatic)
                if automatic:
                    values = profile.read_snapshot(form, item['codigo_barras'])
                    result.update({key: values[field] for field, key in ROLLBACK_FIELDS.items()})
                    result['quantidade_apurada'] = item['quantidade']
                    check_stop()
                    if pause_event is not None and pause_event.is_set():
                        raise CorrectionRequested('Pausa solicitada antes de gravar este produto.')
                    stage('Gravando produto no Mobility')
                    profile.confirm(app, form, item['codigo_barras'], before_confirm)
                    result['verificacao'] = 'retorno_a_busca'
                else:
                    if not approved:
                        stage('Aguardando confirmação no programa' if confirm_from_program
                              else 'Aguardando revisão manual no Mobility')
                        check_stop()
                        confirmation_pending = True
                        record(journal, line, item, 'em_revisao',
                               dados_anteriores=correction.get('dados_anteriores'))
                        if not review(item, result):
                            raise BatchStopped('Revisão interrompida. Confira a edição no Mobility.')
                    if confirm_from_program:
                        check_stop()
                        stage('Reconferindo os dados antes de gravar')
                        profile.verify_prepared(app, form, item, result)
                        stage('Gravando produto autorizado no Mobility')
                        profile.confirm(app, form, item['codigo_barras'], before_confirm)
                    stage('Verificando a gravação no Mobility')
                    profile.verify_saved(app, item, result)
                    result['verificacao'] = 'releitura'
            except BatchStopped as error:
                if confirmation_pending:
                    status, event = 'gravacao_a_conferir', 'line_uncertain'
                    message = 'Gravação a conferir antes de repetir. {}'.format(error)
                else:
                    status, event = 'interrompido_pelo_operador', 'line_review_stop'
                    message = str(error)
                record(journal, line, item, status, motivo=str(error),
                       dados_anteriores=correction.get('dados_anteriores'))
                if notify is not None:
                    notify(event, line, message)
                else:
                    stage(message)
                return confirmed, log, False
            except Exception as error:
                uncertain = confirmation_pending or isinstance(error, ConfirmationPending)
                unattended = automatic and not isinstance(error, CorrectionRequested)
                can_recover = (not unattended and recover is not None
                               and (stop_event is None or not stop_event.is_set()))
                status = 'gravacao_a_conferir' if uncertain or can_recover else 'interrompido'
                record(journal, line, item, status, motivo=str(error),
                       dados_anteriores=correction.get('dados_anteriores'))
                if not isinstance(error, CorrectionRequested):
                    save_error(traceback.format_exc())
                if not can_recover:
                    message = ('Confira a gravação no Mobility antes de repetir. ' if uncertain else '') + str(error)
                    can_continue = False
                    if unattended:
                        try:
                            check_stop()
                            profile.return_to_search(app, item['codigo_barras'])
                            can_continue = True
                        except BatchStopped:
                            pass
                        except Exception as blocked:
                            message = 'Lote encerrado: {}\n{}'.format(blocked, message)
                            record(journal, line, item, status, motivo=message,
                                   dados_anteriores=correction.get('dados_anteriores'))
                    if notify is not None:
                        notify('line_uncertain' if uncertain else 'line_failure', line, message)
                    else:
                        stage('Falha: ' + message)
                    if can_continue:
                        continue
                    return confirmed, log, False
                if pause_event is not None:
                    pause_event.clear()
                stage('Aguardando resolução manual desta linha')
                problem = str(error)
                result = None
                next_product = None
                if confirm_from_program and not automatic and index + 1 < len(pending):
                    next_product = pending[index + 1]
                while recover(item, problem, next_product):
                    try:
                        check_stop()
                        profile.check_start(app)
                        check_stop()
                        stage('Relendo os dados gravados no Mobility')
                        result = profile.read_corrected(app, item['codigo_barras'], correction)
                    except BatchStopped:
                        break
                    except Exception as readiness_error:
                        problem = '{} Volte à busca de produtos e marque a caixa novamente.'.format(readiness_error)
                        continue
                    if next_product is not None:
                        approved_line = next_product[0]
                    break
                if result is None:
                    if notify is not None:
                        notify('line_uncertain', line, 'Confira a gravação no Mobility antes de repetir.')
                    return confirmed, log, False
            result['dados_anteriores'] = correction.get('dados_anteriores')
            record(journal, line, item, 'confirmado', **result)
            confirmed += 1
            summary = ('Confirmado no Mobility' if result.get('verificacao') == 'retorno_a_busca'
                       else 'Conferido no Mobility')
            message = result.get('motivo', summary)
            if notify is not None:
                notify('line_success', line, message)
            else:
                stage(message)
    return confirmed, log, True


def cli():
    parser = argparse.ArgumentParser(description='Cadastro de produtos no Mobility Gestão')
    commands = parser.add_subparsers(dest='command')
    for name in ('modelo', 'conferir', 'importar'):
        command = commands.add_parser(name)
        command.add_argument('excel', type=Path, nargs='?')
        if name == 'importar':
            command.add_argument('--perfil', type=Path, required=True)
            command.add_argument('--retomar', action='store_true')
    inspect = commands.add_parser('inspecionar')
    inspect.add_argument('--executavel', type=Path, required=True)
    commands.add_parser('perfil')
    args = parser.parse_args()
    if args.command is None:
        parser.error('Selecione um comando.')
    if args.command == 'perfil':
        path = Path(__file__).with_name('perfil_mobility_calibrado.json')
        write_profile(path)
        print('Perfil de exemplo criado: {}'.format(path.resolve()))
        return
    if args.command == 'inspecionar':
        inspect_controls(connect(args.executavel))
        return
    if args.excel is None:
        raw_path = input('Caminho do Excel (.xlsx): ').strip().strip('"')
        if not raw_path:
            return
        args.excel = Path(raw_path)
    if args.excel.suffix.lower() != '.xlsx':
        raise ValueError('Selecione um arquivo .xlsx.')
    if args.command == 'modelo':
        template(args.excel)
        print('Modelo criado: {}'.format(args.excel.resolve()))
        return
    batch = read_batch(args.excel)
    preview(batch)
    if args.command == 'importar':
        if input('Digite IMPORTAR para cadastrar este lote no Mobility: ').strip() != 'IMPORTAR':
            return

        def review(item, result):
            print(review_text(item, result))
            print(review_instructions())
            return input('Depois, digite GRAVADO para continuar o lote: ').strip() == 'GRAVADO'

        count, log, completed = run_batch(args.excel, batch, args.perfil, review,
                                          lambda line, message: print('Linha {}: {}'.format(line, message), flush=True),
                                          resume=args.retomar)
        print('{} produto(s) confirmado(s). Log: {}'.format(count, log.resolve()))
        try:
            print('Relatório Excel: {}'.format(export_batch_report(batch).resolve()))
        except Exception as error:
            print('Não foi possível gerar o relatório Excel: {}'.format(error), file=sys.stderr)
        if not completed:
            sys.exit(1)


MOBILITY_FIELDS = ('busca', 'codigo_atual', 'descricao', 'descricao_resumida', 'estoque', 'grupo', 'compra', 'venda', 'ncm')


def number(text):
    text = text.strip()
    if text.startswith('R$'):
        text = text[2:].strip()
    if not re.fullmatch(r'-?(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]+)?', text):
        raise ValueError('Valor numérico inesperado no Mobility: {!r}'.format(text))
    return Decimal(text.replace('.', '').replace(',', '.'))


def stock_after_receipt(current, purchased):
    value = max(Decimal(0), number(current)) + int(purchased)
    return format(value.normalize(), 'f').replace('.', ',')


def connect(executable):
    import ntpath
    import ctypes
    from ctypes import wintypes
    from pywinauto import Application, Desktop
    expected = ntpath.normcase(str(executable))
    if ntpath.basename(expected) != 'erp_gestao.exe':
        raise ValueError('Executavel inesperado no perfil.')
    windows = [w for w in Desktop(backend='win32').windows(visible_only=True)
               if w.class_name() == 'TFrmProdutos']
    if len(windows) != 1:
        raise ValueError('Deixe apenas uma janela Produtos aberta no Mobility.')
    pid = windows[0].process_id()
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k.QueryFullProcessImageNameW.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        raise ValueError('Nao foi possivel verificar o executavel do Mobility.')
    try:
        buf = ctypes.create_unicode_buffer(32768)
        n = wintypes.DWORD(len(buf))
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) or ntpath.normcase(buf.value) != expected:
            raise ValueError('O executavel aberto difere do perfil. Nao prossiga.')
    finally:
        k.CloseHandle(h)
    return Application(backend='win32').connect(process=pid)

def inspect_controls(app):
    def metadata(control):
        return {'class_name': control.class_name(), 'control_id': control.control_id(),
                'foco': control.has_keyboard_focus()}

    for window in app.windows(visible_only=True):
        print(json.dumps({
            'janela': {'title': window.window_text(), 'class_name': window.class_name()},
            'controles': [metadata(control) for control in window.descendants()
                          if control.is_visible()],
        }, ensure_ascii=False, indent=2))


def selector(value, allowed):
    if not isinstance(value, dict) or not value or set(value) - allowed:
        raise ValueError('Seletor inválido no perfil. Use: {}.'.format(', '.join(sorted(allowed))))
    for key, item in value.items():
        valid = type(item) is int if key == 'control_id' else isinstance(item, str) and bool(item.strip())
        if not valid or isinstance(item, str) and item.startswith('<'):
            raise ValueError('Valor inválido em {} no perfil.'.format(key))
    return value


class Profile:
    def __init__(self, config):
        self.executable = config['executavel']
        self.windows = {key: selector(config[key], {'title', 'title_re', 'class_name'})
                        for key in ('lista', 'formulario', 'pergunta_novo')}
        self.fields = {key: self.control_selector(config['campos'][key]) for key in MOBILITY_FIELDS}
        self.rects = config['posicoes_relativas']
        self.buttons = {'sim': self.control_selector(config['sim'])}
        self.new_text = config['mensagem_novo']
        if '{codigo}' not in self.new_text:
            raise ValueError('Use o perfil calibrado com o marcador {codigo}.')
        self.pilot = config.get('teste_unitario', True)
        self.check_stop = lambda: None
        self.allow_new = config.get('permitir_novos', False)

    @staticmethod
    def control_selector(value):
        return selector(value, {'title', 'title_re', 'class_name', 'control_id'})

    def window(self, app, name):
        return app.window(**self.windows[name])

    @staticmethod
    def normalize(text):
        return ' '.join(text.split())

    def dialogs(self, app):
        return [w for w in app.windows(visible_only=True) if w.class_name() == '#32770']

    def form_open(self, app):
        form = self.window(app, 'formulario')
        return form.exists(timeout=0) and form.is_visible()

    def check_search_screen(self, app):
        if self.dialogs(app) or self.sector_picker(app) is not None or self.form_open(app):
            raise ValueError('Feche a ficha ou janela pendente e volte à busca de produtos.')

    def check_start(self, app):
        self.check_search_screen(app)
        listing = self.window(app, 'lista')
        listing.wait('ready', timeout=5)
        self.field(listing, 'busca')
        self.check_search_screen(app)
        if not listing.is_enabled():
            raise ValueError('A busca de produtos está bloqueada por uma janela do Mobility.')
        return listing

    @staticmethod
    def relative_rect(control, root):
        r = control.rectangle()
        return [r.left-root.left, r.top-root.top, r.right-root.left, r.bottom-root.top]

    def locate_control(self, window, label, criteria, expected, ready=True, timeout=12,
                       window_size=(771, 558)):
        # Delphi may use transient HWND-derived control IDs. Do not use an ID
        # alone: require a unique visible match of class and calibrated geometry.
        deadline = time.monotonic() + timeout
        last = 'nenhum controle da classe esperada'
        while True:
            self.check_stop()
            try:
                parent = window.wrapper_object()
                root = parent.rectangle()
                width, height = window_size
                if abs(root.width() - width) > 4 or abs(root.height() - height) > 4:
                    raise ValueError('Janela de {} com tamanho diferente do calibrado '
                                     '({} x {}). Restaure a janela sem maximizar.'.format(label, width, height))
                candidates = []
                nearby = []
                for c in parent.descendants():
                    if c.class_name() != criteria.get('class_name') or not c.is_visible():
                        continue
                    pos = self.relative_rect(c, root)
                    nearby.append('ID {} posicao {} habilitado {}'.format(c.control_id(), pos, c.is_enabled()))
                    if all(abs(a-b)<=4 for a,b in zip(pos, expected)):
                        candidates.append(c)
                if len(candidates)>1:
                    raise ValueError('Mais de um controle corresponde a {}. Operacao bloqueada.'.format(label))
                if len(candidates)==1:
                    c = candidates[0]
                    if not ready or c.is_enabled():
                        return c
                    last = 'controle encontrado, mas desabilitado'
                else:
                    last = '; '.join(nearby) if nearby else 'nenhum controle visivel da classe esperada'
            except ValueError:
                raise
            except Exception as error:
                last = str(error)
            if time.monotonic()>=deadline:
                raise ValueError('Campo {} indisponivel. Esperado: {} em {}. Encontrado: {}. Confira a tela e nao grave alteracoes.'.format(label, criteria.get('class_name'), expected, last))
            time.sleep(0.25)

    def field(self, window, name, ready=True):
        return self.locate_control(window, name, self.fields[name], self.rects[name], ready)

    def focus(self, window, name):
        c = self.field(window, name)
        self.check_stop()
        c.set_focus()
        time.sleep(0.15)
        if not c.has_keyboard_focus():
            raise ValueError('Nao foi possivel focar {}.'.format(name))
        return c

    @staticmethod
    def matches(name, observed, value):
        if name == 'codigo_atual':
            # Only accept padding added by Mobility. Lost digits (including
            # zeros originally supplied by the operator) still fail.
            return (re.fullmatch(r'[0-9]+', value) is not None
                    and len(observed) >= len(value)
                    and observed.endswith(value)
                    and not observed[:-len(value)].strip('0'))
        if name in ('estoque', 'compra', 'venda'):
            return number(observed) == number(value)
        if name == 'grupo':
            return (re.fullmatch(r'[0-9]+', observed) is not None
                    and int(observed) == int(value))
        return observed == value

    def verify(self, window, name, value):
        observed = self.field(window, name, ready=False).window_text().strip()
        try:
            matches = self.matches(name, observed, value)
        except ValueError as error:
            raise ValueError('Não foi possível conferir o campo {}. Esperado: {!r}. {}'
                             .format(name, value, error)) from error
        if not matches:
            if name == 'busca' and len(observed) != len(value):
                raise ValueError('O campo de busca do Mobility reteve {} de {} caracteres do código de barras. '
                                 'A busca foi interrompida.'.format(len(observed), len(value)))
            if name in ('compra', 'venda'):
                raise ValueError('Valor divergente em {}. Esperado: {!r}. Lido: {!r}. Não confirme.'
                                 .format(name, value, observed))
            if name == 'codigo_atual':
                raise ValueError('Código no formulário do Mobility divergente. '
                                 'Esperado: {!r}. Lido: {!r}. Não confirme.'
                                 .format(value, observed))
            if name == 'grupo':
                raise ValueError('Grupo recusado pelo Mobility. Código enviado: {!r}. '
                                 'Código lido: {!r}. Confira o código cadastrado no ERP '
                                 'e não confirme a edição.'.format(value, observed))
            raise ValueError('Valor divergente no campo {}. Nao confirme.'.format(name))
        return observed

    def write(self, window, name, value, verify_immediately=True):
        from pywinauto.keyboard import send_keys
        c = self.focus(window, name)
        monetary = name in ('compra', 'venda')
        # Escape metacharacters in the keyboard grammar; no Enter is sent here.
        literal = ''.join('{' + ch + '}' if ch in '+^%~(){}' else ch for ch in value)
        self.check_stop()
        send_keys('{HOME}+{END}' if monetary else '^a', pause=0.05)
        if not c.has_keyboard_focus():
            raise ValueError('Foco perdido em {}.'.format(name))
        self.check_stop()
        send_keys(literal, with_spaces=True, pause=0.05 if monetary else 0.02,
                  vk_packet=not monetary)
        if verify_immediately:
            return self.verify(window, name, value)

    def tab(self, form, name):
        self.check_stop()
        tab = form.child_window(class_name='TAdvTabSheet', title_re='(?i)^ca&?dastro$' if name=='cadastro' else '(?i)^cus&?tos$')
        if tab.exists(timeout=0) and tab.is_visible():
            return
        panel = self.locate_control(form, 'painel de abas', {'class_name':'TAdvPageControl'}, [3,154,768,540])
        r = panel.rectangle()
        self.check_stop()
        form.wrapper_object().set_focus()
        x, y = r.left+(50 if name=='cadastro' else 165), r.top+14
        self.click_visible(panel, x, y)
        tab.wait('visible', timeout=4)

    def click_visible(self, control, x, y):
        import ctypes
        from ctypes import wintypes
        from pywinauto import mouse

        user = ctypes.windll.user32
        user.WindowFromPoint.argtypes = [wintypes.POINT]
        user.WindowFromPoint.restype = wintypes.HWND
        user.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        user.IsChild.restype = wintypes.BOOL
        hit = user.WindowFromPoint(wintypes.POINT(x, y))
        if (not control.is_visible() or not control.is_enabled()
                or not hit or (hit != control.handle and not user.IsChild(control.handle, hit))):
            raise ValueError('Controle do Mobility indisponível ou coberto. Confira a janela ativa.')
        self.check_stop()
        mouse.click(coords=(x, y))

    def sector_picker(self, app):
        windows = [window for window in app.windows(visible_only=True)
                   if window.class_name() == 'TFrmSetores'
                   and window.window_text().startswith('Setores - Escolha grupo,')]
        if len(windows) > 1:
            raise ValueError('Mais de uma janela Setores aberta no Mobility.')
        return windows[0] if windows else None

    def wait_for(self, condition, timeout):
        deadline = time.monotonic() + timeout
        while True:
            self.check_stop()
            result = condition()
            if result or time.monotonic() >= deadline:
                return result
            time.sleep(0.15)

    def click_center(self, control):
        rect = control.rectangle()
        self.click_visible(control, (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)

    def choose_group(self, app, form, barcode, query, stage):
        from pywinauto.keyboard import send_keys

        by_code = re.fullmatch(r'[0-9]+', query) is not None
        parent = form.wrapper_object()
        if self.sector_picker(app) is not None or not parent.is_enabled() or self.dialogs(app):
            raise ValueError('Resolva a janela pendente antes de selecionar o grupo.')
        self.verify(form, 'codigo_atual', barcode)
        initial_code = self.field(form, 'grupo', ready=False).window_text().strip() if not by_code else ''
        # Botão sem rótulo Win32, imediatamente à direita da descrição do grupo.
        choose = self.locate_control(form, 'Escolher grupo', {'class_name': 'TBitBtn'},
                                     [234, 348, 262, 370], timeout=4)
        self.click_center(choose)
        picker = self.wait_for(lambda: self.sector_picker(app), 4)
        if picker is None or self.dialogs(app):
            raise ValueError('A janela Setores esperada não abriu. Confira o Mobility.')

        # Pesquisa fica no painel sob a grade Grupos; Descrição é outro controle.
        sectors = app.window(handle=picker.handle)
        edit = self.locate_control(sectors, 'Pesquisa de grupo', {'class_name': 'TAdvEdit'},
                                   [7, 323, 176, 344], timeout=4, window_size=(675, 516))
        stage('Pesquisando o grupo {} em Setores'.format(query))
        self.click_center(edit)
        self.check_stop()
        if not edit.has_keyboard_focus() or self.dialogs(app):
            raise ValueError('Foco indisponível no campo Pesquisa de grupo.')
        send_keys('{HOME}+{END}', pause=0.05)
        self.check_stop()
        if not edit.has_keyboard_focus():
            raise ValueError('Foco perdido no campo Pesquisa de grupo.')
        if by_code:
            send_keys(query.lstrip('0'), pause=0.05, vk_packet=False)
            if not self.matches('grupo', edit.window_text().strip(), query) or self.dialogs(app):
                raise ValueError('O Mobility não manteve o código {} no campo Pesquisa.'.format(query))
            ok = self.locate_control(sectors, 'OK de Setores', {'class_name': 'TAdvGlowButton'},
                                     [463, 455, 563, 493], timeout=4, window_size=(675, 516))
            if not re.fullmatch(r'Ok\s*\(F11\)', ok.window_text().replace('&', '').strip(), re.IGNORECASE):
                raise ValueError('O botão OK (F11) não foi identificado em Setores.')
            if self.dialogs(app):
                raise ValueError('Diálogo inesperado durante a pesquisa do grupo.')
            self.click_center(ok)
            if not self.wait_for(lambda: self.sector_picker(app) is None and parent.is_enabled(), 4):
                raise ValueError('O Mobility manteve Setores aberto após o OK.')
        else:
            literal = ''.join('{' + ch + '}' if ch in '+^%~(){}' else ch for ch in query)
            send_keys(literal, with_spaces=True, pause=0.05, vk_packet=True)
            if search_key(self.normalize(edit.window_text())) == search_key(query):
                stage('Aguardando você selecionar o grupo para {!r} no Mobility e pressionar F11.'.format(query))
            else:
                stage('No Mobility, localize {!r} na lista, selecione o grupo e pressione F11.'.format(query))
            self.wait_for_group_choice(app, form, picker, parent)
        if form.wrapper_object().handle != parent.handle or self.dialogs(app):
            raise ValueError('O formulário do produto mudou durante a seleção do grupo.')

        stage('Conferindo o produto e o grupo na aba Cadastro')
        # O Mobility pode exibir Custos ao fechar Setores. Código e grupo ficam em Cadastro.
        self.tab(form, 'cadastro')
        if form.wrapper_object().handle != parent.handle or not parent.is_enabled() or self.dialogs(app):
            raise ValueError('O formulário do produto mudou ao voltar à aba Cadastro.')
        self.verify(form, 'codigo_atual', barcode)
        if by_code:
            return self.verify(form, 'grupo', query), None
        code = self.field(form, 'grupo', ready=False).window_text().strip()
        if not re.fullmatch(r'[0-9]+', code) or not code.lstrip('0'):
            raise ValueError('Nenhum grupo foi aplicado. Pesquise novamente e selecione um grupo.')
        if code.lstrip('0') == initial_code.lstrip('0'):
            raise ValueError('O grupo permaneceu igual ao inicial. Para usar esse grupo, informe seu código na coluna D.')
        name = self.group_name(form)
        if search_key(query) not in search_key(self.normalize(name)):
            raise ValueError('O grupo selecionado ({}) não corresponde à pesquisa {!r}.'.format(name or code, query))
        return code, name

    def wait_for_group_choice(self, app, form, picker, parent):
        while True:
            self.check_stop()
            if self.dialogs(app) or not form.exists(timeout=0):
                raise ValueError('A seleção de grupo foi interrompida no Mobility.')
            current = self.sector_picker(app)
            if current is None:
                if not self.wait_for(parent.is_enabled, 4):
                    raise ValueError('O cadastro permaneceu bloqueado ao fechar Setores.')
                return
            if current.handle != picker.handle:
                raise ValueError('A janela Setores mudou durante a pesquisa.')
            time.sleep(0.15)

    def group_name(self, form):
        # The group description is the read-only field between its code and the picker button.
        return self.locate_control(form, 'Nome do grupo', {'class_name': 'TAdvEdit'},
                                   [67, 349, 230, 370], ready=False, timeout=4).window_text().strip()

    def verify_group(self, form, result):
        self.verify(form, 'grupo', result['codigo_grupo'])
        if result.get('nome_grupo') and self.group_name(form) != result['nome_grupo']:
            raise ValueError('O nome do grupo mudou após a seleção. Confira a edição no Mobility.')

    def lookup_result(self, app, code):
        deadline = time.monotonic()+6
        while time.monotonic()<deadline:
            self.check_stop()
            dialogs = self.dialogs(app)
            if dialogs:
                if len(dialogs)!=1:
                    raise ValueError('Mais de uma janela de dialogo. Confira o Mobility.')
                dialog = dialogs[0]
                expected = self.normalize(self.new_text.replace('{codigo}', code))
                texts = [self.normalize(c.window_text()) for c in dialog.descendants()
                         if c.is_visible() and c.class_name()=='Static']
                if expected not in texts:
                    raise ValueError('Mensagem inesperada. Nao confirme nenhuma alteracao.')
                return dialog
            form = self.window(app,'formulario')
            if form.exists(timeout=0) and form.is_visible():
                return None
            time.sleep(0.15)
        raise ValueError('Resultado da busca nao reconhecido.')

    def search(self, app, code):
        from pywinauto.keyboard import send_keys
        self.check_stop()
        listing = self.check_start(app)
        self.write(listing, 'busca', code)
        search_field = self.field(listing, 'busca')
        self.check_search_screen(app)
        if not search_field.has_keyboard_focus() or search_field.window_text().strip() != code:
            raise ValueError('O foco ou o código na busca mudou antes da pesquisa.')
        self.check_stop()
        send_keys('{ENTER}', pause=0.12)
        return self.lookup_result(app, code)

    def prepare(self, app, item, stage, correction=None, automatic=False):
        stage('Buscando código de barras')
        dialog = self.search(app, item['codigo_barras'])
        is_new = dialog is not None
        if correction is not None:
            correction['tipo'] = 'novo' if is_new else 'existente'
            correction['estoque_anterior'] = '0' if is_new else None
            if is_new:
                correction['dados_anteriores'] = {'existe': False}
        if is_new:
            if not self.allow_new:
                raise ValueError('Produto inexistente. Neste primeiro teste, clique Nao no Mobility e use um produto existente.')
            missing = [k for k in ('descricao','grupo','ncm') if not item[k]]
            if missing:
                raise ValueError('Produto novo. Complete: '+', '.join(missing))
            group_input = item['grupo']
            if (re.fullmatch(r'[0-9]+', group_input) and not group_input.lstrip('0')
                    or not any(char.isalnum() for char in group_input)):
                raise ValueError('Grupo: informe na coluna D um código maior que zero ou parte do nome.')
            candidates = [c for c in dialog.descendants() if c.class_name()=='Button' and c.control_id()==6 and c.window_text()=='&Sim' and c.is_visible() and c.is_enabled()]
            if len(candidates)!=1:
                raise ValueError('Botao Sim nao identificado com seguranca.')
            self.check_stop()
            candidates[0].click()
        form = self.window(app,'formulario')
        form.wait('ready',timeout=5)
        self.tab(form,'cadastro')
        self.verify(form,'codigo_atual',item['codigo_barras'])
        if not is_new:
            current = self.field(form, 'estoque', False).window_text().strip()
            if correction is not None:
                number(current)
                correction['estoque_anterior'] = current
                correction['dados_anteriores'] = self.read_snapshot(form, item['codigo_barras'])
        description = self.write(form,'descricao',item['descricao']) if is_new else self.field(form,'descricao',False).window_text().strip()
        if not description:
            raise ValueError('Descricao vazia. Confira o produto.')
        if is_new:
            self.focus(form,'descricao_resumida')
            current = self.field(form, 'estoque', False).window_text().strip()
        if not is_new and not automatic and number(current) < 0:
            raise ValueError('Estoque negativo: revise manualmente antes de somar a compra.')
        stock = item['quantidade'] if is_new else stock_after_receipt(current,item['quantidade'])
        stage('Preenchendo o estoque')
        self.write(form, 'estoque', stock)
        group = None
        if is_new:
            stage('Selecionando o grupo em Setores')
            group = self.choose_group(app, form, item['codigo_barras'], item['grupo'], stage)
        stage('Abrindo a aba Custos')
        self.tab(form, 'custos')
        if self.dialogs(app):
            raise ValueError('Diálogo inesperado ao abrir Custos. Não confirme.')
        stage('Preenchendo o preço de custo')
        self.write(form, 'compra', item['compra'], verify_immediately=False)
        # Delphi can format or recalculate prices when the control loses focus.
        self.focus(form, 'venda')
        if self.dialogs(app):
            raise ValueError('Diálogo inesperado após preencher o custo. Não confirme.')
        self.verify(form, 'compra', item['compra'])
        stage('Preenchendo o preço de venda')
        self.write(form, 'venda', item['venda'], verify_immediately=False)
        self.focus(form, 'ncm' if is_new else 'compra')
        if self.dialogs(app):
            raise ValueError('Diálogo inesperado após preencher o preço de venda. Não confirme.')
        self.verify(form, 'venda', item['venda'])
        if is_new:
            stage('Preenchendo o NCM')
            self.write(form, 'ncm', item['ncm'])
        stage('Conferindo os dados do produto')
        result = {'tipo':'novo' if is_new else 'existente','descricao_etiqueta':description,
                  'estoque_anterior':None if is_new else current,'estoque_enviado':stock,'verificacao':'operador'}
        if group is not None:
            result['codigo_grupo'], result['nome_grupo'] = group
        self.verify_prepared(app, form, item, result)
        return form, result

    def verify_prepared(self, app, form, item, result):
        self.check_stop()
        if self.dialogs(app) or not form.is_visible() or not form.is_enabled():
            raise ValueError('Formulário indisponível ou diálogo aberto. Não confirme.')
        is_new = result['tipo'] == 'novo'
        self.tab(form,'cadastro')
        self.verify(form,'codigo_atual',item['codigo_barras'])
        self.verify(form,'estoque',result['estoque_enviado'])
        if is_new:
            self.verify(form,'descricao',item['descricao'])
            self.verify_group(form, result)
        self.tab(form,'custos')
        self.verify(form,'compra',item['compra'])
        self.verify(form,'venda',item['venda'])
        if is_new:
            self.verify(form, 'ncm', item['ncm'])
        if self.dialogs(app):
            raise ValueError('Diálogo inesperado antes da confirmação. Não confirme.')

    def click_form_button(self, app, form, title, code, before_click=None):
        self.check_stop()
        parent = form.wrapper_object()
        if not parent.is_visible() or not parent.is_enabled() or self.dialogs(app):
            raise ValueError('Formulário indisponível ou diálogo aberto no Mobility.')
        buttons = [control for control in parent.descendants()
                   if control.class_name() == 'TAdvGlowButton'
                   and control.window_text().replace('&', '').strip().lower() == title.lower()
                   and control.is_visible() and control.is_enabled()]
        if len(buttons) != 1:
            raise ValueError('Botão {} não identificado com segurança no Mobility.'.format(title))
        control = buttons[0]
        rect = control.rectangle()
        if rect.width() <= 0 or rect.height() <= 0:
            raise ValueError('Área inválida para o botão {}.'.format(title))
        self.check_stop()
        if before_click is not None:
            before_click()
        try:
            self.check_stop()
            if (form.wrapper_object().handle != parent.handle or self.dialogs(app)
                    or not parent.is_enabled() or not control.is_enabled() or not control.is_visible()):
                raise ValueError('O formulário mudou antes de acionar {}.'.format(title))
            parent.set_focus()
            self.verify(form, 'codigo_atual', code)
            self.click_center(control)
            if not self.wait_for(lambda: self.dialogs(app) or not self.form_open(app), 5):
                raise ValueError('A ficha permaneceu aberta após {}. Confira o produto no Mobility.'
                                 .format(title))
            self.check_start(app)
        except Exception as error:
            if before_click is not None:
                raise ConfirmationPending(str(error)) from error
            raise

    def confirm(self, app, form, code, before_confirm):
        self.tab(form, 'cadastro')
        self.verify(form, 'codigo_atual', code)
        self.click_form_button(app, form, 'Confirmar', code, before_confirm)

    def return_to_search(self, app, code):
        if self.dialogs(app):
            dialog = self.lookup_result(app, code)
            if dialog is None:
                raise ValueError('O aviso do Mobility mudou durante a recuperação da busca.')
            self.decline_new(dialog)
        elif self.sector_picker(app) is None and self.form_open(app):
            form = self.window(app, 'formulario')
            self.tab(form, 'cadastro')
            self.click_form_button(app, form, 'Cancelar', code)
            return
        self.check_start(app)

    def decline_new(self, dialog):
        buttons = [control for control in dialog.descendants()
                   if control.class_name() == 'Button' and control.control_id() == 7
                   and search_key(control.window_text().replace('&', '').strip()) == 'nao'
                   and control.is_visible() and control.is_enabled()]
        if len(buttons) != 1:
            raise ValueError('Feche o aviso de produto inexistente no Mobility.')
        self.check_stop()
        buttons[0].click()

    def verify_saved(self, app, item, result):
        if self.search(app, item['codigo_barras']) is not None:
            raise ValueError('Produto não encontrado na conferência após a gravação.')
        form = self.window(app, 'formulario')
        form.wait('ready', timeout=5)
        self.tab(form, 'cadastro')
        self.verify(form, 'codigo_atual', item['codigo_barras'])
        saved_stock = self.verify(form, 'estoque', result['estoque_enviado'])
        is_new = result['tipo'] == 'novo'
        if is_new:
            description = self.verify(form, 'descricao', item['descricao'])
            self.verify_group(form, result)
            group = result['codigo_grupo']
        else:
            description = self.field(form, 'descricao', False).window_text().strip()
            group = self.field(form, 'grupo', False).window_text().strip()
        self.tab(form, 'custos')
        cost = self.verify(form, 'compra', item['compra'])
        sale = self.verify(form, 'venda', item['venda'])
        ncm = (self.verify(form, 'ncm', item['ncm']) if is_new else
               self.field(form, 'ncm', False).window_text().strip())
        self.tab(form, 'cadastro')
        self.click_form_button(app, form, 'Cancelar', item['codigo_barras'])
        result.update(descricao_etiqueta=description, codigo_grupo=group, ncm=ncm,
                      compra=cost, venda=sale, quantidade_apurada=item['quantidade'],
                      estoque_enviado=saved_stock)


    def read_snapshot(self, form, code):
        self.tab(form, 'cadastro')
        self.verify(form, 'codigo_atual', code)
        fields = ('descricao', 'estoque', 'grupo', 'compra', 'venda', 'ncm')
        snapshot = {'existe': True}
        for field in fields:
            if field == 'compra':
                self.tab(form, 'custos')
            snapshot[field] = self.field(form, field, False).window_text().strip()
        self.tab(form, 'cadastro')
        self.verify(form, 'codigo_atual', code)
        return snapshot

    @staticmethod
    def snapshot_matches(current, expected):
        for field in ROLLBACK_FIELDS:
            left, right = current[field], expected[field]
            if left and right and field in ('estoque', 'compra', 'venda'):
                if number(left) != number(right):
                    return False
            elif left and right and field == 'grupo' and left.isdigit() and right.isdigit():
                if int(left) != int(right):
                    return False
            elif left != right:
                return False
        return True

    def restore_product(self, app, code, before, after, before_change):
        form = self.window(app, 'formulario')
        if form.exists(timeout=0) and form.is_visible():
            raise ValueError('Feche a ficha aberta e volte à busca de produtos.')
        dialog = self.search(app, code)
        if dialog is not None:
            self.decline_new(dialog)
            self.check_start(app)
            return 'O cadastro anterior não foi localizado.' if before['existe'] else None

        form.wait('ready', timeout=5)
        current = self.read_snapshot(form, code)
        if not before['existe']:
            reason = 'Produto novo. Confira vínculos e desfaça o cadastro no Mobility, se aplicável.'
        elif self.snapshot_matches(current, before):
            reason = None
        elif not self.snapshot_matches(current, after):
            reason = 'A ficha atual diverge do fim do lote. Confira a reversão no Mobility.'
        elif any(before[field] != after[field] for field in ('descricao', 'grupo', 'ncm')):
            reason = 'Descrição, grupo ou NCM mudou. Restaure os dados anteriores no Mobility.'
        elif not all(before[field] for field in ('estoque', 'compra', 'venda')):
            reason = 'Há campos anteriores em branco. Restaure a ficha no Mobility.'
        else:
            values = {field: format(number(before[field]), 'f').replace('.', ',')
                      for field in ('estoque', 'compra', 'venda')}
            self.write(form, 'estoque', values['estoque'])
            self.tab(form, 'custos')
            self.write(form, 'compra', values['compra'], verify_immediately=False)
            self.focus(form, 'venda')
            self.write(form, 'venda', values['venda'], verify_immediately=False)
            self.focus(form, 'compra')
            if not self.snapshot_matches(self.read_snapshot(form, code), before):
                raise ValueError('Os campos restaurados divergiram antes de gravar.')
            self.confirm(app, form, code, before_change)
            if self.search(app, code) is not None:
                raise ValueError('Produto não localizado após reverter.')
            form.wait('ready', timeout=5)
            saved = self.read_snapshot(form, code)
            self.click_form_button(app, form, 'Cancelar', code)
            if not self.snapshot_matches(saved, before):
                raise ValueError('A releitura não confirmou a reversão.')
            return None
        self.click_form_button(app, form, 'Cancelar', code)
        return reason

    def read_corrected(self, app, code, correction):
        if self.search(app, code) is not None:
            raise ValueError('Produto não localizado. Feche o aviso e confira se a gravação foi concluída.')
        form = self.window(app, 'formulario')
        form.wait('ready', timeout=5)
        saved = self.read_snapshot(form, code)
        self.click_form_button(app, form, 'Cancelar', code)

        previous = correction.get('estoque_anterior')
        current_stock = number(saved['estoque'])
        quantity = current_stock - number(previous) if previous else None
        if not saved['descricao']:
            raise ValueError('A descrição gravada está vazia. Confira a ficha do produto.')
        if quantity is not None and quantity <= 0:
            raise ValueError('O estoque gravado não aumentou em relação ao saldo anterior. Confira a entrada.')
        received = format(quantity, 'f').replace('.', ',') if quantity is not None else None
        cost, sale = (format(number(saved[field]), 'f').replace('.', ',') for field in ('compra', 'venda'))
        details = ('Dados relidos no Mobility\n{}\nEstoque gravado: {}\n'
                   'Quantidade apurada pela variação de estoque: {}\nCusto: R$ {} · Venda: R$ {}\n'
                   'Grupo: {} · NCM: {}').format(saved['descricao'], saved['estoque'],
                                                received or 'saldo anterior indisponível',
                                                cost, sale, saved['grupo'] or '—', saved['ncm'] or '—')
        return {'verificacao': 'releitura_apos_correcao', 'motivo': details,
                'tipo': correction.get('tipo'), 'descricao_etiqueta': saved['descricao'],
                'estoque_anterior': previous, 'estoque_enviado': saved['estoque'], 'quantidade_apurada': received,
                'compra': cost, 'venda': sale, 'codigo_grupo': saved['grupo'], 'ncm': saved['ncm']}



PROFILE_EXAMPLE = r'''{
  "executavel": "\\\\user-pc\\gestaomp\\erp_gestao.exe",
  "lista": {
    "title": "Produtos",
    "class_name": "TFrmProdutos"
  },
  "formulario": {
    "title_re": "^Produtos - .+$",
    "class_name": "TFrmProdutos"
  },
  "pergunta_novo": {
    "class_name": "#32770"
  },
  "mensagem_novo": "Código \"{codigo}\" não encontrado,\r\n> Deseja cadastrá-lo ?",
  "sim": {
    "title": "&Sim",
    "class_name": "Button",
    "control_id": 6
  },
  "teste_unitario": false,
  "permitir_novos": true,
  "campos": {
    "busca": {
      "control_id": 197786,
      "class_name": "TAdvEdit"
    },
    "codigo_atual": {
      "control_id": 132284,
      "class_name": "TDBAdvEdit"
    },
    "descricao": {
      "control_id": 132274,
      "class_name": "TDBAdvEdit"
    },
    "descricao_resumida": {
      "control_id": 132286,
      "class_name": "TDBAdvEdit"
    },
    "estoque": {
      "control_id": 132520,
      "class_name": "TDBAdvEdit"
    },
    "grupo": {
      "control_id": 132528,
      "class_name": "TDBAdvEdit"
    },
    "compra": {
      "control_id": 132540,
      "class_name": "TDBAdvEdit"
    },
    "venda": {
      "control_id": 197840,
      "class_name": "TDBAdvEdit"
    },
    "ncm": {
      "control_id": 132554,
      "class_name": "TDBAdvEdit"
    }
  },
  "posicoes_relativas": {
    "busca": [
      24,
      101,
      195,
      122
    ],
    "codigo_atual": [
      23,
      218,
      212,
      239
    ],
    "descricao": [
      25,
      261,
      346,
      282
    ],
    "descricao_resumida": [
      353,
      261,
      530,
      282
    ],
    "estoque": [
      26,
      307,
      129,
      328
    ],
    "grupo": [
      26,
      349,
      62,
      370
    ],
    "compra": [
      31,
      285,
      136,
      306
    ],
    "venda": [
      304,
      285,
      415,
      306
    ],
    "ncm": [
      303,
      389,
      384,
      410
    ]
  }
}'''


def write_profile(path):
    with path.open('x', encoding='utf-8') as output:
        output.write(PROFILE_EXAMPLE + '\n')


from queue import Empty, Queue
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk


def downloads_directory():
    if sys.platform == 'win32':
        # Respeita a localização da pasta Downloads escolhida no Windows.
        folder_id = (ctypes.c_uint32 * 4).from_buffer_copy(
            uuid.UUID('374de290-123f-4565-9164-39c4925e467b').bytes_le)
        path = ctypes.c_wchar_p()
        try:
            if ctypes.windll.shell32.SHGetKnownFolderPath(
                    ctypes.byref(folder_id), 0, None, ctypes.byref(path)) == 0 and path.value:
                if os.path.isdir(path.value):
                    return path.value
        except (AttributeError, OSError):
            pass
        finally:
            if path:
                ctypes.windll.ole32.CoTaskMemFree(path)
    home = os.path.expanduser('~')
    downloads = os.path.join(home, 'Downloads')
    return downloads if os.path.isdir(downloads) else home


# Desktop palette adapted to the reference, with solid surfaces for legacy Tk.
C = {'bg':'#f6f4fa','nav':'#fbfaff','surface':'#ffffff','raised':'#f5f1fa',
     'border':'#ded6e9','strong':'#afa1c2','text':'#20172c','muted':'#5c5269',
     'accent':'#5424a7','accent_hover':'#421881','accent_ink':'#ffffff',
     'hover':'#f0e8fa','selected':'#eadefa','selected_ink':'#3b1772',
     'mark':'#39196c','mark_ink':'#ffffff','metric_border':'#c8b6e2',
     'success':'#17673f','danger':'#a32242','amber':'#765113','violet':'#583889',
     'blue_bg':'#efe6fa','green_bg':'#e3f4e9','red_bg':'#fce6ec',
     'amber_bg':'#fff0d9','violet_bg':'#f0e7fd'}
SPACE_SM, SPACE_MD, SPACE_LG = 8, 12, 16
RADIUS_CONTROL, RADIUS_PANEL = 14, 18
MOTION_FAST = 0.180
STOPPING = 'Parada solicitada. Aguardando a etapa atual.'

# Paths on a 20 × 20 grid. Tk renders them locally without an icon font.
ICON_PATHS = {
    'box': (((10, 2), (17, 6), (17, 14), (10, 18), (3, 14), (3, 6), (10, 2)),
            ((3, 6), (10, 10), (17, 6)), ((10, 10), (10, 18))),
    'tag': (((2, 10), (10, 2), (17, 2), (17, 9), (9, 17), (2, 10)),
            ((13, 6), (14, 6), (14, 5), (13, 5), (13, 6))),
    'chart': (((3, 16), (3, 11), (6, 11), (6, 16), (3, 16)),
              ((9, 16), (9, 7), (12, 7), (12, 16), (9, 16)),
              ((15, 16), (15, 3), (18, 3), (18, 16), (15, 16))),
    'settings': (((2, 5), (18, 5)), ((2, 10), (18, 10)), ((2, 15), (18, 15)),
                 ((6, 3), (6, 7)), ((14, 8), (14, 12)), ((8, 13), (8, 17))),
    'file': (((4, 2), (11, 2), (16, 7), (16, 18), (4, 18), (4, 2)),
             ((11, 2), (11, 7), (16, 7)), ((7, 11), (13, 11)), ((7, 14), (13, 14))),
    'grid': (((2, 3), (18, 3), (18, 17), (2, 17), (2, 3)), ((2, 8), (18, 8)),
             ((2, 12), (18, 12)), ((7, 3), (7, 17)), ((13, 3), (13, 17))),
    'folder': (((2, 5), (8, 5), (10, 7), (18, 7), (18, 16), (2, 16), (2, 5)),),
    'check': (((3, 10), (8, 15), (17, 5)),),
    'stop': (((4, 4), (16, 4), (16, 16), (4, 16), (4, 4)),),
    'auto': (((11, 2), (4, 11), (9, 11), (8, 18), (16, 8), (11, 8), (11, 2)),),
    'next': (((3, 10), (17, 10)), ((11, 4), (17, 10), (11, 16))),
    'back': (((3, 10), (17, 10)), ((9, 4), (3, 10), (9, 16))),
    'print': (((5, 7), (5, 2), (15, 2), (15, 7)), ((5, 14), (2, 14), (2, 7), (18, 7),
               (18, 14), (15, 14)), ((5, 12), (15, 12), (15, 18), (5, 18), (5, 12))),
    'download': (((10, 2), (10, 12)), ((6, 8), (10, 12), (14, 8)),
                 ((3, 13), (3, 17), (17, 17), (17, 13))),
}


def line_icon(root, paths, color, size):
    image = tk.PhotoImage(master=root, width=size, height=size)
    for path in paths:
        for start, end in zip(path, path[1:]):
            x, y = start
            dx, dy = end[0] - x, end[1] - y
            length = max(abs(dx), abs(dy)) * 2
            for step in range(length + 1):
                px = round((x + dx * step / length) * (size - 2) / 20)
                py = round((y + dy * step / length) * (size - 2) / 20)
                image.put(color, to=(px, py, px + 2, py + 2))
    return image


def static_font_file(path):
    # Legacy GDI needs a static sfnt face. Inspect the table directory because
    # a variable font can also have a .ttf extension and a plain filename.
    def has_static_tables(source, offset):
        source.seek(offset)
        header = source.read(12)
        if header[:4] not in (b'\x00\x01\x00\x00', b'OTTO', b'true'):
            return False
        count = struct.unpack('>H', header[4:6])[0]
        tables = source.read(16 * count)
        return len(tables) == 16 * count and b'fvar' not in {
            tables[index:index + 4] for index in range(0, len(tables), 16)}

    try:
        with path.open('rb') as source:
            header = source.read(12)
            if header[:4] != b'ttcf':
                return has_static_tables(source, 0)
            count = struct.unpack('>I', header[8:12])[0]
            if not 0 < count <= 256:
                return False
            offsets = struct.unpack('>{}I'.format(count), source.read(4 * count))
            return all(has_static_tables(source, offset) for offset in offsets)
    except (OSError, struct.error):
        return False


def load_private_fonts(folder):
    if os.name != 'nt':
        return 0
    import ctypes
    from ctypes import wintypes
    add_font = ctypes.windll.gdi32.AddFontResourceExW
    add_font.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p)
    add_font.restype = ctypes.c_int
    loaded = 0
    for directory in (folder, folder / 'fonts'):
        if directory.is_dir():
            for path in sorted(directory.iterdir()):
                if (path.is_file() and path.name.lower().startswith('inter')
                        and path.suffix.lower() in ('.ttf', '.otf', '.ttc') and static_font_file(path)):
                    loaded += add_font(str(path), 0x10, None)  # FR_PRIVATE
    return loaded


def motion_ease_enter(progress):
    # styles/motion.css: cubic-bezier(.16, 1, .3, 1)
    left, right = 0.0, 1.0
    for _ in range(12):
        t = (left + right) / 2
        remain = 1 - t
        x = 3 * remain * t * (0.16 * remain + 0.3 * t) + t ** 3
        if x < progress:
            left = t
        else:
            right = t
    return 1 - (1 - (left + right) / 2) ** 3


def client_animation_enabled():
    if os.name != 'nt':
        return False
    try:
        import ctypes
        from ctypes import wintypes
        value = wintypes.BOOL()
        found = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)
        return bool(found and value.value)
    except (AttributeError, OSError):
        return False


def configure_ui_dpi():
    if os.name != 'nt':
        return
    user = ctypes.windll.user32
    try:
        set_thread_dpi = user.SetThreadDpiAwarenessContext
    except AttributeError:
        # Windows 7 only supports a process-wide setting. Call before Tk().
        user.SetProcessDPIAware()
        return
    get_thread_dpi = user.GetThreadDpiAwarenessContext
    get_thread_dpi.restype = ctypes.c_void_p
    get_awareness = user.GetAwarenessFromDpiAwarenessContext
    get_awareness.argtypes = (ctypes.c_void_p,)
    get_awareness.restype = ctypes.c_int
    if get_awareness(get_thread_dpi()) <= 0:
        # Keep the Mobility worker's DPI context independent of the Tk window.
        set_thread_dpi.argtypes = (ctypes.c_void_p,)
        set_thread_dpi.restype = ctypes.c_void_p
        set_thread_dpi(ctypes.c_void_p(-2))  # DPI_AWARENESS_CONTEXT_SYSTEM_AWARE


def rounded_mask(size, radius):
    for y in range(size):
        dy = max(radius - y - 0.5, y + 0.5 - (size - radius), 0)
        inset = int(max(0, radius - (radius * radius - dy * dy) ** 0.5) + 0.5)
        yield y, inset


def control_image(root, fill, outline, background, radius=RADIUS_CONTROL, size=None):
    size = size or 2 * radius + 3
    image = tk.PhotoImage(master=root, width=size, height=size)
    image.put(background, to=(0, 0, size, size))
    for y, inset in rounded_mask(size, radius):
        image.put(outline, to=(inset, y, size - inset, y + 1))
    for y, inset in rounded_mask(size - 2, radius - 1):
        image.put(fill, to=(1 + inset, y + 1, size - 1 - inset, y + 2))
    return image


class Panel(tk.Frame):
    def __init__(self, parent, fill, outline, background):
        tk.Frame.__init__(self, parent, bg=fill)
        canvas = tk.Canvas(self, bg=background, highlightthickness=0, borderwidth=0)
        canvas.place(x=0, y=0, relwidth=1, relheight=1)

        def draw(event):
            width, height = event.width - 1, event.height - 1
            radius = min(RADIUS_PANEL, width / 2, height / 2)
            canvas.delete('panel')
            canvas.create_polygon(
                radius, 0, width - radius, 0, width, 0, width, radius,
                width, height - radius, width, height, width - radius, height,
                radius, height, 0, height, 0, height - radius, 0, radius, 0, 0,
                smooth=True, fill=fill, outline=outline, tags='panel')

        canvas.bind('<Configure>', draw)



class ProductEditor:
    def __init__(self, window, preview=None, on_import=None):
        self.window = window
        self.preview_only = preview is not None
        self.preview_rows = preview[1] if self.preview_only else None
        self.dialog = tk.Toplevel(window.root)
        self.dialog.title('Editor de produtos')
        self.dialog.configure(bg=C['bg'])
        self.dialog.transient(window.root)
        self.dialog.grab_set()
        self.dialog.geometry('{}x{}'.format(window.root.winfo_width(), window.root.winfo_height()))
        self.dialog.minsize(700, 455)
        self.dialog.protocol('WM_DELETE_WINDOW', self.close)
        self.reference = window.reference
        self.entry = None
        self.column = 0
        self.dirty = False

        content = tk.Frame(self.dialog, bg=C['bg'])
        content.pack(fill='both', expand=True, padx=16, pady=12)
        title = 'Prévia da planilha' if self.preview_only else 'Editor de produtos'
        hint = ('{} · {} linha(s) na aba Produtos'.format(preview[0].name, len(preview[1]))
                if self.preview_only else 'Duplo clique ou F2 para editar. Cole várias células com Ctrl+V.')
        window.label(content, title, 19, True, bg=C['bg']).pack(anchor='w')
        window.label(content, hint,
                     bg=C['bg'], color=C['muted']).pack(anchor='w', pady=(2, 10))
        actions = tk.Frame(content, bg=C['bg'])
        actions.pack(fill='x', pady=(0, 8))
        if not self.preview_only:
            for label, action in (('Abrir rascunho', self.open_draft), ('Adicionar linha', self.add_row),
                                  ('Remover linha', self.remove_row)):
                window.button(actions, label, action, background=C['bg']).pack(side='left', padx=(0, 6))
            window.button(actions, 'Consultar NCM', self.show_ncm, background=C['bg']).pack(side='right')

        frame = tk.Frame(content, bg=C['surface'])
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        columns = ('linha',) + tuple(FIELDS) + (('status_excel',) if self.preview_only else ())
        self.grid = ttk.Treeview(frame, columns=columns, show='headings', height=7,
                                 selectmode='browse', style='Mobility.Treeview')
        self.grid.heading('linha', text='#')
        self.grid.column('linha', width=44, stretch=False, anchor='center')
        for field, (label, width) in FIELDS.items():
            self.grid.heading(field, text=label, anchor='w')
            self.grid.column(field, width=max(85, width * 6), stretch=False)
        if self.preview_only:
            self.grid.heading('status_excel', text=STATUS_HEADER)
            self.grid.column('status_excel', width=165, stretch=False)
        self.grid.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(frame, orient='vertical', command=self.scroll_y)
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=self.scroll_x)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        self.grid.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.grid.tag_configure('alternate', background=C['nav'])
        if not self.preview_only:
            self.grid.bind('<Button-1>', self.pick)
            self.grid.bind('<Double-1>', self.open_cell)
            self.grid.bind('<F2>', self.open_cell)
            self.grid.bind('<Return>', self.open_cell)
            self.grid.bind('<Control-v>', self.paste)
            self.grid.bind('<Control-V>', self.paste)
            self.grid.bind('<MouseWheel>', lambda event: self.finish_cell())

        footer = tk.Frame(content, bg=C['bg'])
        footer.pack(fill='x', pady=(8, 0))
        self.status = tk.StringVar(self.dialog, 'Prévia somente para leitura.' if self.preview_only
                                   else 'Cada linha representa um produto.')
        window.label(content, variable=self.status, bg=C['bg'], color=C['muted'],
                     wraplength=670, justify='left').pack(anchor='w', pady=(5, 0))
        if self.preview_only:
            for index, values in enumerate(preview[1]):
                self.grid.insert('', 'end', values=values, tags=('alternate',) if index % 2 else ())
            self.dialog.bind('<Escape>', lambda event: self.close())
            window.button(footer, 'Cancelar', self.close, background=C['bg']).pack(side='left')
            proceed = window.button(footer, 'Usar planilha', lambda: on_import(self),
                                    True, background=C['bg'], icon='next')
            proceed.pack(side='right')
            proceed.focus_set()
        else:
            window.button(footer, 'Salvar rascunho', lambda: self.save(False),
                          background=C['bg']).pack(side='left')
            window.button(footer, 'Salvar e conferir lote', lambda: self.save(True),
                          True, background=C['bg']).pack(side='right')
            for _ in range(8):
                self.append_row()
        children = self.grid.get_children()
        if children:
            self.focus_row(children[0])

    def append_row(self, values=None):
        index = len(self.grid.get_children())
        values = ('',) * len(FIELDS) if values is None else tuple(values)
        return self.grid.insert('', 'end', values=(index + 2,) + values,
                                tags=('alternate',) if index % 2 else ())

    def focus_row(self, row):
        self.grid.selection_set(row)
        self.grid.focus(row)
        self.grid.see(row)
        self.grid.focus_set()

    def add_row(self):
        self.finish_cell()
        self.focus_row(self.append_row())
        self.column = 0

    def remove_row(self):
        self.finish_cell()
        row = self.grid.focus()
        if not row:
            return
        values = [self.grid.set(row, field) for field in FIELDS]
        removed = self.grid.index(row)
        self.grid.delete(row)
        self.dirty |= any(values)
        remaining = self.grid.get_children()
        if not remaining:
            remaining = (self.append_row(),)
        for index, iid in enumerate(remaining):
            self.grid.set(iid, 'linha', index + 2)
            self.grid.item(iid, tags=('alternate',) if index % 2 else ())
        self.focus_row(remaining[min(removed, len(remaining) - 1)])

    def pick(self, event):
        self.finish_cell()
        column = self.grid.identify_column(event.x)
        if column and column != '#1':
            self.column = int(column[1:]) - 2

    def scroll_y(self, *args):
        self.finish_cell()
        self.grid.yview(*args)

    def scroll_x(self, *args):
        self.finish_cell()
        self.grid.xview(*args)

    def open_cell(self, event=None):
        self.finish_cell()
        row = self.grid.focus()
        if not row:
            return 'break'
        field = tuple(FIELDS)[self.column]
        self.grid.see(row)
        self.grid.update_idletasks()
        box = self.grid.bbox(row, field)
        if box and (box[0] < 0 or box[0] + box[2] > self.grid.winfo_width()):
            columns = self.grid['columns']
            total = sum(self.grid.column(key, 'width') for key in columns)
            offset = sum(self.grid.column(key, 'width') for key in columns[:self.column + 1])
            self.grid.xview_moveto(offset / total)
            self.grid.update_idletasks()
            box = self.grid.bbox(row, field)
        if not box or box[0] >= self.grid.winfo_width():
            return 'break'
        x, y, width, height = box
        entry = ttk.Entry(self.grid, font=(self.window.body_font, 10))
        self.entry = entry, row, field
        entry.insert(0, self.grid.set(row, field))
        entry.select_range(0, 'end')
        entry.place(x=max(0, x), y=y, width=min(width, self.grid.winfo_width() - max(0, x)), height=height)
        entry.bind('<FocusOut>', lambda event: self.finish_cell())
        entry.bind('<Escape>', lambda event: self.finish_cell(False))
        entry.bind('<Return>', lambda event: self.move_cell(True))
        entry.bind('<Tab>', lambda event: self.move_cell(False))
        entry.bind('<Control-v>', self.paste)
        entry.bind('<Control-V>', self.paste)
        entry.focus_set()
        return 'break'

    def finish_cell(self, save=True):
        if self.entry is not None:
            entry, row, field = self.entry
            self.entry = None
            if save:
                value = entry.get()
                self.dirty |= value != self.grid.set(row, field)
                self.grid.set(row, field, value)
            entry.destroy()

    def move_cell(self, down):
        self.finish_cell()
        row = self.grid.focus()
        if not down:
            self.column = (self.column + 1) % len(FIELDS)
        if down or self.column == 0:
            row = self.grid.next(row) or self.append_row()
        self.focus_row(row)
        return self.open_cell()

    def paste(self, event):
        try:
            text = self.dialog.clipboard_get()
        except tk.TclError:
            return 'break'
        if self.entry is not None and '\t' not in text and '\n' not in text and '\r' not in text:
            return None
        try:
            rows = list(csv.reader(io.StringIO(text, newline=''), delimiter='\t', strict=True))
        except csv.Error:
            self.status.set('A área copiada contém células que não puderam ser lidas.')
            return 'break'
        fields = tuple(FIELDS)[self.column:]
        if any(len(values) > len(fields) for values in rows):
            self.status.set('A área copiada ultrapassa a última coluna.')
            return 'break'
        self.finish_cell()
        row = self.grid.focus() or self.append_row()
        for values in rows:
            row = row or self.append_row()
            for field, value in zip(fields, values):
                self.grid.set(row, field, value)
            row = self.grid.next(row)
        self.dirty |= bool(rows)
        self.status.set('{} linha(s) colada(s).'.format(len(rows)))
        return 'break'

    def open_draft(self):
        self.finish_cell()
        if not self.can_discard():
            return
        name = filedialog.askopenfilename(parent=self.dialog, initialdir=downloads_directory(),
                                          filetypes=[('Excel', '*.xlsx')])
        if not name:
            return
        try:
            rows = editor_rows(Path(name))
        except Exception as error:
            self.status.set(str(error))
            return
        self.grid.delete(*self.grid.get_children())
        for values in rows:
            self.append_row(values)
        self.append_row()
        self.focus_row(self.grid.get_children()[0])
        self.column = 0
        self.dirty = False
        self.status.set('Rascunho aberto. Salve uma nova cópia para preservar o original.')

    def save(self, import_now):
        self.finish_cell()
        rows = [tuple(self.grid.set(row, field) for field in FIELDS)
                for row in self.grid.get_children()]
        while rows and not any(value.strip() for value in rows[-1]):
            rows.pop()
        name = filedialog.asksaveasfilename(parent=self.dialog, defaultextension='.xlsx',
                                           initialfile='produtos.xlsx', filetypes=[('Excel', '*.xlsx')])
        if not name:
            return
        path = Path(name)
        try:
            if path.suffix.lower() != '.xlsx':
                raise ValueError('Digite um nome com extensão .xlsx.')
            template(path, rows, self.reference, validate=import_now)
        except FileExistsError:
            self.status.set('Escolha outro nome para preservar o arquivo existente.')
            return
        except Exception as error:
            messagebox.showerror('Confira a planilha', str(error), parent=self.dialog)
            return
        self.dirty = False
        self.status.set('Rascunho salvo em {}.'.format(path.name))
        if import_now:
            self.dialog.destroy()
            self.window.load_batch(path)

    def can_discard(self):
        return not self.dirty or messagebox.askyesno('Alterações no editor',
                                                     'Descartar as alterações ainda não salvas?',
                                                     default='no', parent=self.dialog)

    def close(self):
        self.finish_cell()
        if self.can_discard():
            self.dialog.destroy()

    def show_ncm(self):
        self.finish_cell()
        target = self.grid.focus()
        dialog = tk.Toplevel(self.dialog)
        dialog.title('Referência de NCM')
        dialog.geometry('720x410')
        dialog.minsize(520, 300)
        dialog.transient(self.dialog)
        dialog.grab_set()
        content = tk.Frame(dialog, bg=C['bg'])
        content.pack(fill='both', expand=True, padx=14, pady=12)
        query = tk.StringVar(dialog)
        note = tk.StringVar(dialog)
        bar = tk.Frame(content, bg=C['bg'])
        bar.pack(fill='x', pady=(0, 6))
        self.window.label(bar, 'Buscar', bg=C['bg']).pack(side='left', padx=(0, 8))
        search = ttk.Entry(bar, textvariable=query)
        search.pack(side='left', fill='x', expand=True)
        self.window.label(content, variable=note, bg=C['bg'], color=C['muted']).pack(anchor='w')
        list_frame = tk.Frame(content)
        list_frame.pack(fill='both', expand=True, pady=6)
        results = ttk.Treeview(list_frame, columns=('ncm', 'descricao'), show='headings',
                               selectmode='browse', style='Mobility.Treeview')
        results.heading('ncm', text='NCM')
        results.column('ncm', width=90, stretch=False)
        results.heading('descricao', text='Descrição', anchor='w')
        results.column('descricao', width=580)
        scroller = ttk.Scrollbar(list_frame, command=results.yview)
        results.configure(yscrollcommand=scroller.set)
        scroller.pack(side='right', fill='y')
        results.pack(fill='both', expand=True)
        detail = tk.StringVar(dialog)
        self.window.label(content, variable=detail, bg=C['bg'], wraplength=665,
                          justify='left').pack(anchor='w')
        results.bind('<<TreeviewSelect>>',
                     lambda event: detail.set(results.set(results.focus(), 'descricao'))
                     if results.focus() else detail.set(''))

        def refresh(*args):
            term = search_key(query.get().strip())
            digits = term.replace('.', '')
            hits = [(code, desc) for code, desc in self.reference[0]
                    if (digits.isdigit() and digits in code) or term in search_key(desc)]
            for item in results.get_children():
                results.delete(item)
            detail.set('')
            for code, desc in hits[:200]:
                results.insert('', 'end', iid=code, values=(code, desc))
            note.set('{} · {} código(s){}'.format(self.reference[1], len(hits),
                                                 ' · refine para ver os demais' if len(hits) > 200 else ''))

        def close():
            dialog.destroy()
            self.dialog.grab_set()

        def insert(event=None):
            selection = results.selection()
            if selection:
                row = target or self.append_row()
                code = selection[0]
                self.dirty |= self.grid.set(row, 'ncm') != code
                self.grid.set(row, 'ncm', code)
                close()
                self.column = tuple(FIELDS).index('ncm')
                self.focus_row(row)

        def load_reference():
            name = filedialog.askopenfilename(parent=dialog, filetypes=[('JSON', '*.json')])
            if not name and item['descricao']:
                return
            try:
                reference = import_ncm_reference(Path(name))
            except Exception as error:
                messagebox.showerror('Referência NCM', str(error), parent=dialog)
                return
            self.reference = reference
            self.window.reference = self.reference
            refresh()

        actions = tk.Frame(content, bg=C['bg'])
        actions.pack(fill='x', pady=(8, 0))
        self.window.button(actions, 'Importar JSON oficial', load_reference, background=C['bg']).pack(side='left')
        self.window.button(actions, 'Baixar do Classif', lambda: webbrowser.open(NCM_SOURCE),
                           background=C['bg']).pack(side='left', padx=6)
        self.window.button(actions, 'Usar NCM nesta linha', insert, True, background=C['bg']).pack(side='right')
        results.bind('<Double-1>', insert)
        dialog.protocol('WM_DELETE_WINDOW', close)
        query.trace('w', refresh)
        refresh()
        search.focus_set()


def save_error(text):
    for folder in (Path(__file__).parent, Path(tempfile.gettempdir())):
        try:
            path = folder / 'mobility_erros.txt'
            with path.open('a', encoding='utf-8') as out:
                out.write('\n{}\n{}\n'.format(time.strftime('%Y-%m-%d %H:%M:%S'), text))
            return str(path)
        except Exception:
            pass
    return 'CMD'


# Stocks measured in the supplied ZebraDesigner models (millimetres).
# Name, width, height, columns, horizontal gap, content layout.
LABEL_MODELS = (
    ('Código de barras', 33, 21, 3, 3, 'barcode'),
    ('Etiqueta de preço', 32, 21, 3, 3, 'price'),
    ('Toys Landy', 50, 75, 2, 0, 'toys'),
)
LABEL_DOTS_MM = 8
LABEL_JOB_FORMAT = 'SilviaStore/etiquetas'
DEFAULT_LABEL_PRINTER = 'ZDesigner TLP 2844 (Copiar 1)'
SETTINGS_DEFAULTS = {'label_model': LABEL_MODELS[0][0], 'labels_by_product': False,
                     'reduce_motion': False, 'label_printer': DEFAULT_LABEL_PRINTER}


def settings_path():
    return ncm_cache().with_name('cadastro-mobility-settings.json')


def load_settings(path):
    settings = dict(SETTINGS_DEFAULTS)
    try:
        with path.open('r', encoding='utf-8') as source:
            data = json.load(source)
    except (OSError, ValueError):
        return settings
    if isinstance(data, dict):
        if data.get('label_model') in tuple(model[0] for model in LABEL_MODELS):
            settings['label_model'] = data['label_model']
        if isinstance(data.get('label_printer'), str):
            settings['label_printer'] = data['label_printer']
            if settings['label_printer'] == 'Zebra TLP 2844':
                settings['label_printer'] = DEFAULT_LABEL_PRINTER
        for key in ('labels_by_product', 'reduce_motion'):
            if isinstance(data.get(key), bool):
                settings[key] = data[key]
    return settings


def save_json_atomically(path, data):
    os.makedirs(str(path.parent), exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=str(path.parent),
                                         delete=False) as output:
            temp = output.name
            json.dump(data, output, ensure_ascii=False, indent=2)
        os.replace(temp, str(path))
        temp = None
    finally:
        if temp is not None:
            os.unlink(temp)


CODE128_PATTERNS = (
    '212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 '
    '221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 '
    '221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 '
    '212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 '
    '231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 '
    '231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 '
    '314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 '
    '112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 '
    '111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 '
    '214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 '
    '114131 311141 411131 211412 211214 211232 2331112'
).split()


def code128_numeric(code):
    if re.fullmatch(r'[0-9]+', code) is None:
        raise ValueError('O código de barras deve conter apenas dígitos.')
    if len(code) % 2:
        values = [104, ord(code[0]) - 32]
        if len(code) > 1:
            values.append(99)  # Switch from B to numeric pairs (C).
        code = code[1:]
    else:
        values = [105]
    values.extend(int(code[index:index + 2]) for index in range(0, len(code), 2))
    checksum = (values[0] + sum(index * value for index, value in enumerate(values[1:], 1))) % 103
    return [CODE128_PATTERNS[value] for value in values + [checksum, 106]]


def label_price(value):
    whole, cents = value.split(',')
    return 'R$ {:,}'.format(int(whole)).replace(',', '.') + ',' + cents


def label_paper(model):
    _, width, height, columns, gap, _ = model
    return width * columns + gap * (columns - 1), height


class LabelQueue:
    def __init__(self, entries, columns, by_product):
        self.entries = entries  # (worksheet line, product, copies)
        self.columns = columns
        self.by_product = by_product
        self.ends = []
        self.total = sum(entry[2] for entry in entries)
        end = 0
        for _, _, copies in entries:
            end += (copies + columns - 1) // columns if by_product else copies
            self.ends.append(end)
        self.pages = end if by_product else (end + columns - 1) // columns

    def page(self, index):
        if self.by_product:
            item_index = bisect_right(self.ends, index)
            start = self.ends[item_index - 1] if item_index else 0
            entry = self.entries[item_index]
            return [entry] * min(self.columns, entry[2] - (index - start) * self.columns)
        return [self.entries[bisect_right(self.ends, slot)]
                for slot in range(index * self.columns, min((index + 1) * self.columns, self.total))]


def read_label_job(path):
    with path.open('r', encoding='utf-8-sig') as source:
        data = json.load(source)
    if (not isinstance(data, dict) or data.get('formato') != LABEL_JOB_FORMAT
            or type(data.get('versao')) is not int or data['versao'] != 1):
        raise ValueError('Escolha um arquivo .ldl gerado pela aba Etiquetas da SilviaStore.')
    model = next((option for option in LABEL_MODELS if option[-1] == data.get('modelo')), None)
    rows = data.get('produtos')
    by_product = data.get('separar_por_produto')
    if model is None or not isinstance(rows, list) or not rows or type(by_product) is not bool:
        raise ValueError('Modelo, produtos ou agrupamento inválido no arquivo .ldl.')

    entries = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError('Produto {} inválido no arquivo .ldl.'.format(index))
        name, code, copies = row.get('descricao'), row.get('codigo_barras'), row.get('copias')
        if (not isinstance(name, str) or not name.strip() or not isinstance(code, str)
                or (code and re.fullmatch(r'[0-9]+', code) is None)
                or (model[-1] != 'price' and not code)
                or type(copies) is not int or not 1 <= copies <= 999999999):
            raise ValueError('Descrição, código de barras ou cópias inválidas no produto {}.'.format(index))
        item = {'descricao': name, 'codigo_barras': code,
                'venda': price(row.get('venda'), 'venda')}
        entries.append((index, item, copies))
    return model, LabelQueue(entries, model[3], by_product)


def save_label_job(path, model, queue):
    rows = []
    for _, item, copies in queue.entries:
        row = {key: item[key] for key in ('descricao', 'codigo_barras', 'venda')}
        row['copias'] = copies
        rows.append(row)
    save_json_atomically(path, {'formato': LABEL_JOB_FORMAT, 'versao': 1, 'modelo': model[-1],
                                'separar_por_produto': queue.by_product, 'produtos': rows})


def list_printers():
    import win32print
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    records = win32print.EnumPrinters(flags, None, 4)
    return sorted({record['pPrinterName'] for record in records if record['pPrinterName']},
                  key=str.lower)


class LabelGDI:
    def __init__(self):
        self.api = ctypes.WinDLL('gdi32', use_last_error=True)
        handle, number, string = wintypes.HANDLE, ctypes.c_int, wintypes.LPCWSTR
        pointer = ctypes.c_void_p

        def bind(name, result, *args):
            function = getattr(self.api, name)
            function.restype, function.argtypes = result, args
            setattr(self, name, function)

        class DocInfo(ctypes.Structure):
            _fields_ = [('size', number), ('name', string), ('output', string),
                        ('datatype', string), ('flags', wintypes.DWORD)]

        self.DocInfo = DocInfo
        bind('CreateCompatibleDC', handle, handle)
        bind('CreateDCW', handle, string, string, string, pointer)
        bind('CreateDIBSection', handle, handle, pointer, number, ctypes.POINTER(pointer), handle, wintypes.DWORD)
        bind('CreateFontW', handle, *([number] * 13 + [string]))
        bind('SelectObject', handle, handle, handle)
        bind('DeleteObject', wintypes.BOOL, handle)
        bind('DeleteDC', wintypes.BOOL, handle)
        bind('SetBkMode', number, handle, number)
        bind('GetTextExtentPoint32W', wintypes.BOOL, handle, string, number, ctypes.POINTER(wintypes.SIZE))
        bind('ExtTextOutW', wintypes.BOOL, handle, number, number, wintypes.UINT,
             ctypes.POINTER(wintypes.RECT), string, wintypes.UINT, pointer)
        bind('PatBlt', wintypes.BOOL, handle, number, number, number, number, wintypes.DWORD)
        bind('GetDeviceCaps', number, handle, number)
        bind('SetStretchBltMode', number, handle, number)
        bind('StretchDIBits', number, handle, *([number] * 8 + [pointer, pointer, number, wintypes.DWORD]))
        bind('StartDocW', number, handle, ctypes.POINTER(DocInfo))
        for name in ('StartPage', 'EndPage', 'EndDoc', 'AbortDoc'):
            bind(name, number, handle)
        bind('GdiFlush', wintypes.BOOL)

    @staticmethod
    def check(result):
        if not result or result < 0 or result == ctypes.c_void_p(-1).value:
            raise OSError('O Windows retornou um erro ao preparar ou enviar a etiqueta.')
        return result


class LabelSurface:
    def __init__(self, gdi, width, height):
        self.gdi = gdi
        self.width, self.height = width, height
        self.stride = (width * 3 + 3) & ~3
        self.info = struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 24, 0, 0, 0, 0, 0, 0)
        self.bits = ctypes.c_void_p()
        self.dc = None
        self.bitmap = None
        self.original_bitmap = None
        self.fonts = {}
        self.original_font = None

    def __enter__(self):
        gdi = self.gdi
        self.dc = gdi.check(gdi.CreateCompatibleDC(None))
        try:
            self.bitmap = gdi.check(gdi.CreateDIBSection(self.dc, self.info, 0,
                                                        ctypes.byref(self.bits), None, 0))
            self.original_bitmap = gdi.check(gdi.SelectObject(self.dc, self.bitmap))
            gdi.check(gdi.SetBkMode(self.dc, 1))  # Transparent text backgrounds.
            self.clear()
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, exc_type, value, trace):
        gdi = self.gdi
        if self.original_font:
            gdi.SelectObject(self.dc, self.original_font)
        for handle in self.fonts.values():
            gdi.DeleteObject(handle)
        if self.original_bitmap:
            gdi.SelectObject(self.dc, self.original_bitmap)
        if self.bitmap:
            gdi.DeleteObject(self.bitmap)
        gdi.DeleteDC(self.dc)

    def clear(self):
        self.gdi.check(self.gdi.PatBlt(self.dc, 0, 0, self.width, self.height, 0x00FF0062))

    def use_font(self, pixels, bold):
        key = (pixels, bold)
        if key not in self.fonts:
            # Arial and monochrome rendering keep fine strokes crisp on the thermal printer.
            self.fonts[key] = self.gdi.check(self.gdi.CreateFontW(
                -pixels, 0, 0, 0, 700 if bold else 400, 0, 0, 0, 1, 0, 0, 3, 0, 'Arial'))
        previous = self.gdi.check(self.gdi.SelectObject(self.dc, self.fonts[key]))
        if self.original_font is None:
            self.original_font = previous

    def measure(self, text):
        size = wintypes.SIZE()
        length = len(text.encode('utf-16-le')) // 2
        self.gdi.check(self.gdi.GetTextExtentPoint32W(self.dc, text, length, ctypes.byref(size)))
        return size.cx, size.cy

    def word_lines(self, text, width):
        lines, line = [], ''
        for word in text.split():
            if self.measure(word)[0] > width:
                return []
            candidate = (line + ' ' + word) if line else word
            if line and self.measure(candidate)[0] > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        return lines + [line] if line else []

    def text(self, box, text, maximum, minimum, bold=False, wrap=False, paint=True):
        x, y, width, height = box
        for pixels in range(maximum, minimum - 1, -1):
            self.use_font(pixels, bold)
            lines = self.word_lines(text, width - 4) if wrap else [text]
            step = self.measure('Ágj')[1]
            if lines and step * len(lines) <= height and all(
                    self.measure(line)[0] <= width - 4 for line in lines):
                if paint:
                    bounds = wintypes.RECT(x, y, x + width, y + height)
                    top = y + (height - step * len(lines)) // 2
                    for index, line in enumerate(lines):
                        left = x + (width - self.measure(line)[0]) // 2
                        length = len(line.encode('utf-16-le')) // 2
                        self.gdi.check(self.gdi.ExtTextOutW(self.dc, left, top + index * step,
                                                            4, ctypes.byref(bounds), line, length, None))
                return
        raise ValueError('O texto "{}" não cabe inteiro neste modelo. Selecione um modelo maior.'.format(text))

    def barcode(self, box, code, paint=True):
        x, y, width, height = box
        patterns = code128_numeric(code)
        modules = len(patterns) * 11 + 2  # STOP occupies 13 modules.
        unit = min(4, width // (modules + 20))  # Leave a quiet zone of 10 modules per side.
        if unit < 1:
            raise ValueError('O código {} não cabe sem reduzir as barras a menos de um ponto. '
                             'Selecione um modelo maior.'.format(code))
        if not paint:
            return
        x += (width - modules * unit) // 2
        for pattern in patterns:
            for index, digits in enumerate(pattern):
                run = int(digits) * unit
                if index % 2 == 0:
                    self.gdi.check(self.gdi.PatBlt(self.dc, x, y, run, height, 0x00000042))
                x += run

    def preview_image(self, root):
        self.gdi.check(self.gdi.GdiFlush())
        raw = ctypes.string_at(self.bits, self.stride * self.height)
        # The source is monochrome RGB24, so its BGR order is immaterial.
        pixel_rows = [raw[y * self.stride:y * self.stride + self.width * 3] for y in range(self.height)]
        data = ('P6\n{} {}\n255\n'.format(self.width, self.height)).encode('ascii') + b''.join(pixel_rows)
        return tk.PhotoImage(master=root, data=data, format='PPM')


def draw_product_label(surface, model, slot, item, paint=True):
    _, width, _, _, gap, layout = model
    offset = slot * (width + gap)
    name = item['descricao']
    if not name.strip():
        raise ValueError('Inclua a descrição completa do produto em Editar descrição e preço.')
    amount = label_price(item['venda'])

    def box(x, y, right, bottom):
        return tuple(round(value * LABEL_DOTS_MM)
                     for value in (offset + x, y, right - x, bottom - y))

    if layout == 'price':
        surface.text(box(1, 1, width - 1, 10), name, 25, 11, True, True, paint)
        surface.text(box(1, 10.5, width - 1, 20), amount, 52, 15, True, paint=paint)
        return

    code = item['codigo_barras']
    if layout == 'toys':
        surface.text(box(2, 3, width - 2, 10), 'Decorie Presentes', 30, 18, True, paint=paint)
        surface.barcode(box(2, 12, width - 2, 35), code, paint)
        surface.text(box(2, 36, width - 2, 41), code, 24, 14, paint=paint)
        surface.text(box(2, 44, width - 2, 57), name, 32, 15, True, True, paint)
        surface.text(box(2, 60, width - 2, 72), amount, 63, 20, True, paint=paint)
    else:
        surface.text(box(1, 1, width - 1, 7), name, 22, 11, True, True, paint)
        surface.barcode(box(1, 7.5, width - 1, 12.5), code, paint)
        surface.text(box(1, 12.5, width - 1, 15), code, 14, 10, paint=paint)
        surface.text(box(1, 15.25, width - 1, 20), amount, 38, 15, True, paint=paint)


def validate_label_queue(surface, model, queue):
    for line, item, _ in queue.entries:
        try:
            draw_product_label(surface, model, 0, item, paint=False)
        except ValueError as error:
            raise ValueError('Linha {}: {}'.format(line, error))


def print_label_queue(printer, model, queue):
    gdi = LabelGDI()
    paper_width, paper_height = label_paper(model)
    raster_width, raster_height = paper_width * LABEL_DOTS_MM, paper_height * LABEL_DOTS_MM
    with LabelSurface(gdi, raster_width, raster_height) as surface:
        validate_label_queue(surface, model, queue)
        import win32print
        try:
            handle = win32print.OpenPrinter(printer)
            try:
                info = win32print.GetPrinter(handle, 2)
                printer = info['pPrinterName']
            finally:
                win32print.ClosePrinter(handle)
        except Exception as error:
            raise RuntimeError('Abrir impressora "{}": {}. Confira o nome instalado no Windows.'.format(printer, error))
        ctypes.set_last_error(0)
        dc = gdi.CreateDCW(None, printer, None, None)
        if not dc:
            first_error = ctypes.get_last_error()
            ctypes.set_last_error(0)
            dc = gdi.CreateDCW('WINSPOOL', printer, None, None)
            if not dc:
                raise RuntimeError('CreateDCW: impressora "{}"; driver "{}"; porta "{}"; erros {} / {}. '
                                   'Teste uma página pelo Windows e confira o driver e o spooler.'.format(
                                       printer, info.get('pDriverName'), info.get('pPortName'),
                                       first_error, ctypes.get_last_error()))
        sent = 0
        job_open = False
        try:
            dpi_x, dpi_y = (gdi.check(gdi.GetDeviceCaps(dc, cap)) for cap in (88, 90))
            sx, sy = dpi_x / 25.4, dpi_y / 25.4
            physical_x, physical_y, offset_x, offset_y = (
                gdi.GetDeviceCaps(dc, cap) for cap in (110, 111, 112, 113))
            available_x, available_y = (gdi.GetDeviceCaps(dc, cap) for cap in (8, 10))
            dimensions = (physical_x / sx, physical_y / sy)
            if abs(dimensions[0] - paper_width) > 2 or abs(dimensions[1] - paper_height) > 1:
                raise ValueError('Configure a mídia da impressora para {} × {} mm. '
                                 'O driver está usando {:.1f} × {:.1f} mm.'.format(
                                     paper_width, paper_height, *dimensions))
            # The compact labels reserve 1 mm on each side and 0.75 mm below;
            # Toys Landy reserves more space. Prevent clipping in the driver.
            margin_x = 2 if model[-1] == 'toys' else 1
            margin_bottom = 3 if model[-1] == 'toys' else 0.75
            if (offset_x > round(margin_x * sx) or offset_y > round(sy)
                    or offset_x + available_x < round((paper_width - margin_x) * sx)
                    or offset_y + available_y < round((paper_height - margin_bottom) * sy)):
                raise ValueError('A área de impressão do driver corta o modelo. Confira o '
                                 'tamanho da mídia, a orientação e as margens da impressora.')
            doc = gdi.DocInfo(ctypes.sizeof(gdi.DocInfo), 'SilviaStore - Etiquetas', None, None, 0)
            gdi.check(gdi.StartDocW(dc, ctypes.byref(doc)))
            job_open = True
            for page_index in range(queue.pages):
                surface.clear()
                for slot, (_, item, _) in enumerate(queue.page(page_index)):
                    draw_product_label(surface, model, slot, item)
                gdi.check(gdi.GdiFlush())
                gdi.check(gdi.StartPage(dc))
                gdi.check(gdi.SetStretchBltMode(dc, 3))  # COLORONCOLOR
                result = gdi.StretchDIBits(dc, -offset_x, -offset_y,
                                           round(paper_width * sx), round(paper_height * sy),
                                           0, 0, raster_width, raster_height, surface.bits,
                                           surface.info, 0, 0x00CC0020)
                gdi.check(result)
                gdi.check(gdi.EndPage(dc))
                sent += 1
            gdi.check(gdi.EndDoc(dc))
            job_open = False
        except Exception as error:
            if job_open:
                gdi.AbortDoc(dc)
                raise RuntimeError('{} {} de {} fileira(s) processada(s). '
                                   'Confira a fila e a saída da impressora antes de repetir.'.format(
                                       error, sent, queue.pages))
            raise
        finally:
            gdi.DeleteDC(dc)




class LabelTab:
    def __init__(self, window, parent):
        self.window = window
        self.root = window.root
        self.batch = OrderedDict()
        self.sheet_batch = None
        self.opened_job = False
        self.copies = {}
        self.page_index = 0
        self.queue = None
        self.photo = None
        self.printing = False
        self.result = Queue()
        self.model = tk.StringVar(self.root, window.settings['label_model'])
        self.copy_value = tk.StringVar(self.root)
        self.selected_only = tk.BooleanVar(self.root, False)
        self.by_product = tk.BooleanVar(self.root, window.settings['labels_by_product'])
        self.summary = tk.StringVar(self.root)
        self.page_text = tk.StringVar(self.root)
        self.error_text = tk.StringVar(self.root)

        actions = tk.Frame(parent, bg=C['bg'])
        actions.pack(side='bottom', fill='x', pady=(SPACE_SM, 0))
        self.print_button = window.button(actions, 'Imprimir etiquetas', self.choose_printer,
                                           True, background=C['bg'], icon='print')
        self.print_button.pack(side='right')
        self.save_job_button = window.button(actions, 'Salvar .ldl', self.save_job, background=C['bg'])
        self.save_job_button.pack(side='right', padx=(0, SPACE_SM))
        self.open_job_button = window.button(actions, 'Abrir .ldl', self.open_job, background=C['bg'])
        self.open_job_button.pack(side='left')

        panes = tk.Frame(parent, bg=C['bg'])
        panes.pack(fill='both', expand=True)
        panes.columnconfigure(0, minsize=276)
        panes.columnconfigure(1, weight=1)
        panes.rowconfigure(0, weight=1)
        products = window.card(panes)
        products.grid(row=0, column=0, sticky='nsew', padx=(0, SPACE_MD))
        side = tk.Frame(products, bg=C['surface'])
        side.pack(fill='both', expand=True, padx=SPACE_MD, pady=SPACE_SM)
        window.label(side, 'Produtos e cópias', 13, True).pack(anchor='w')
        self.load_button = window.button(side, 'Abrir Excel', self.open_excel, icon='folder')
        self.load_button.pack(anchor='w', pady=(4, SPACE_SM))
        self.copy_hint = window.label(side, size=9, color=C['muted'])
        self.copy_hint.pack(side='bottom', anchor='w', pady=(5, 0))
        self.edit_button = window.button(side, 'Editar descrição e preço', self.edit_product)
        self.edit_button.pack(side='bottom', anchor='w', pady=(SPACE_SM, 0))
        copies_row = tk.Frame(side, bg=C['surface'])
        copies_row.pack(side='bottom', fill='x', pady=(SPACE_SM, 0))
        window.label(copies_row, 'Cópias').pack(side='left')
        self.minus_button = window.button(copies_row, '−', lambda: self.apply_copies(delta=-1))
        self.minus_button.pack(side='left', padx=(6, 2))
        self.copy_entry = ttk.Entry(copies_row, textvariable=self.copy_value, width=9)
        self.copy_entry.pack(side='left')
        self.copy_entry.bind('<Return>', self.apply_copies)
        self.plus_button = window.button(copies_row, '+', lambda: self.apply_copies(delta=1))
        self.plus_button.pack(side='left', padx=(2, 6))
        self.apply_button = window.button(copies_row, 'Aplicar', self.apply_copies)
        self.apply_button.pack(side='left')
        table_frame = tk.Frame(side, bg=C['surface'])
        table_frame.pack(fill='both', expand=True)
        self.products = ttk.Treeview(table_frame, style='Mobility.Treeview', columns=('name', 'copies'),
                                     show='headings', selectmode='browse', height=4)
        self.products.heading('name', text='Produto')
        self.products.heading('copies', text='Cópias')
        self.products.column('name', width=164, minwidth=120)
        self.products.column('copies', width=76, stretch=False, anchor='center')
        scroll = ttk.Scrollbar(table_frame, command=self.products.yview)
        self.products.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.products.pack(side='left', fill='both', expand=True)
        self.products.bind('<<TreeviewSelect>>', self.select_product)

        preview = window.card(panes)
        preview.grid(row=0, column=1, sticky='nsew')
        controls = tk.Frame(preview, bg=C['surface'])
        controls.pack(fill='x', padx=SPACE_MD, pady=(SPACE_SM, 4))
        window.label(controls, 'Pré-visualização', 12, True).pack(side='left')
        self.model_picker = ttk.Combobox(controls, state='readonly', textvariable=self.model,
                                         values=tuple(model[0] for model in LABEL_MODELS), width=17)
        self.model_picker.pack(side='right')
        self.model_picker.bind('<<ComboboxSelected>>', self.reset_preview)
        options = tk.Frame(preview, bg=C['surface'])
        options.pack(fill='x', padx=SPACE_MD)
        self.single_button = ttk.Checkbutton(options, text='Só o selecionado', variable=self.selected_only,
                                             command=self.reset_preview)
        self.single_button.pack(side='left')
        self.separate_button = ttk.Checkbutton(options, text='Separar por produto', variable=self.by_product,
                                               command=self.reset_preview)
        self.separate_button.pack(side='right')
        window.label(preview, variable=self.summary, size=9, color=C['muted']).pack(
            anchor='w', padx=SPACE_MD, pady=(2, 4))

        navigation = tk.Frame(preview, bg=C['surface'])
        navigation.pack(side='bottom', fill='x', padx=SPACE_MD, pady=SPACE_SM)
        self.previous = window.button(navigation, 'Anterior', lambda: self.change_page(-1))
        self.previous.pack(side='left')
        self.next = window.button(navigation, 'Próxima', lambda: self.change_page(1))
        self.next.pack(side='right')
        window.label(navigation, variable=self.page_text, size=9).pack(expand=True)
        warning = window.label(preview, variable=self.error_text, color=C['danger'], size=9, justify='left')
        warning.pack(side='bottom', fill='x', padx=SPACE_MD)
        warning.bind('<Configure>', lambda event: warning.configure(wraplength=event.width))

        canvas_frame = tk.Frame(preview, bg=C['raised'])
        canvas_frame.pack(fill='both', expand=True, padx=SPACE_MD)
        self.canvas = tk.Canvas(canvas_frame, bg=C['raised'], width=1, height=1, highlightthickness=0)
        x_scroll = ttk.Scrollbar(canvas_frame, orient='horizontal', command=self.canvas.xview)
        y_scroll = ttk.Scrollbar(canvas_frame, command=self.canvas.yview)
        x_scroll.pack(side='bottom', fill='x')
        y_scroll.pack(side='right', fill='y')
        self.canvas.configure(xscrollcommand=x_scroll.set, yscrollcommand=y_scroll.set)
        self.canvas.pack(side='left', fill='both', expand=True)

    def open_excel(self):
        self.window.load(for_labels=True)

    def refresh(self):
        if self.sheet_batch is not self.window.batch:
            self.sheet_batch = self.window.batch
            self.opened_job = False
            entries = [(line, item, int(item['quantidade'])) for line, item in self.sheet_batch]
            self.set_products(entries)

    def set_products(self, entries):
        self.batch = OrderedDict((line, dict(item)) for line, item, _ in entries)
        self.copies = {line: copies for line, _, copies in entries}
        self.copy_hint.configure(text='Cópias carregadas do .ldl' if self.opened_job else
                                 'Cópias iniciais = quantidade comprada')
        rows = self.products.get_children()
        if rows:
            self.products.delete(*rows)
        for line, item, copies in entries:
            self.products.insert('', 'end', iid=str(line),
                                 values=(item['descricao'] or item['codigo_barras'], copies))
        if self.batch:
            first = str(next(iter(self.batch)))
            self.products.selection_set(first)
            self.products.focus(first)
        self.select_product(refresh=False)
        self.reset_preview()

    def open_job(self):
        if self.printing:
            return
        path = filedialog.askopenfilename(parent=self.root, title='Abrir lote de etiquetas',
                                          filetypes=[('Lote de etiquetas SilviaStore', '*.ldl')])
        if not path:
            return
        try:
            model, queue = read_label_job(Path(path))
        except (OSError, ValueError) as error:
            messagebox.showerror('Abrir lote de etiquetas', str(error), parent=self.root)
            return
        self.sheet_batch = self.window.batch
        self.opened_job = True
        self.model.set(model[0])
        self.by_product.set(queue.by_product)
        self.selected_only.set(False)
        self.set_products(queue.entries)
        self.window.feedback('Lote .ldl aberto. Confira a prévia antes de imprimir.', 'success')

    def save_job(self):
        if self.printing or not self.queue.pages or self.error_text.get():
            return
        model, queue = self.preview_model, self.queue
        path = filedialog.asksaveasfilename(parent=self.root, title='Salvar lote para imprimir depois',
                                            initialfile='etiquetas.ldl', defaultextension='.ldl',
                                            filetypes=[('Lote de etiquetas SilviaStore', '*.ldl')])
        if not path:
            return
        try:
            width, height = label_paper(model)
            with LabelSurface(LabelGDI(), width * LABEL_DOTS_MM, height * LABEL_DOTS_MM) as surface:
                validate_label_queue(surface, model, queue)
            save_label_job(Path(path), model, queue)
        except (OSError, ValueError) as error:
            messagebox.showerror('Salvar lote de etiquetas', str(error), parent=self.root)
            return
        self.window.feedback('{} etiqueta(s) salva(s) em {}.'.format(queue.total, Path(path).name),
                             'success')

    def selected_line(self):
        selected = self.products.selection()
        return int(selected[0]) if selected else None

    def select_product(self, event=None, refresh=True):
        line = self.selected_line()
        self.copy_value.set(str(self.copies[line]) if line is not None else '')
        if not self.printing:
            state = 'normal' if line is not None else 'disabled'
            for control in (self.copy_entry, self.apply_button, self.minus_button,
                            self.plus_button, self.edit_button):
                control.configure(state=state)
            if refresh and self.selected_only.get():
                self.reset_preview()

    def apply_copies(self, event=None, delta=0):
        line = self.selected_line()
        if line is None or self.printing:
            return
        value = self.copy_value.get().strip()
        if re.fullmatch(r'[0-9]{1,9}', value) is None:
            messagebox.showerror('Cópias por produto', 'Informe um inteiro de 0 a 999.999.999. '
                                 'Use 0 para excluir o produto da impressão.', parent=self.root)
            return
        copies = min(999999999, max(0, int(value) + delta))
        self.copies[line] = copies
        self.copy_value.set(str(copies))
        self.products.set(str(line), 'copies', copies)
        self.page_index = 0
        self.render_preview(line)

    def edit_product(self):
        line = self.selected_line()
        if line is None or self.printing:
            return
        item = self.batch[line]
        popup = tk.Toplevel(self.root)
        popup.title('Editar etiqueta')
        popup.transient(self.root)
        popup.resizable(False, False)
        panel = tk.Frame(popup, bg=C['surface'], padx=SPACE_LG, pady=SPACE_LG)
        panel.pack(fill='both', expand=True)
        self.window.label(panel, 'Descrição na etiqueta').pack(anchor='w')
        description = ttk.Entry(panel, width=42)
        description.insert(0, item['descricao'])
        description.pack(fill='x', pady=(2, SPACE_SM))
        self.window.label(panel, 'Preço na etiqueta (R$)').pack(anchor='w')
        sale = ttk.Entry(panel, width=14)
        sale.insert(0, item['venda'])
        sale.pack(anchor='w', pady=(2, SPACE_MD))
        actions = tk.Frame(panel, bg=C['surface'])
        actions.pack(fill='x')
        self.window.button(actions, 'Cancelar', popup.destroy).pack(side='left')

        def apply(event=None):
            name = description.get().strip()
            if not name:
                messagebox.showerror('Editar etiqueta', 'Informe a descrição da etiqueta.', parent=popup)
                description.focus_set()
                return
            try:
                amount = price(sale.get(), 'venda')
            except ValueError as error:
                messagebox.showerror('Editar etiqueta', str(error), parent=popup)
                sale.focus_set()
                return
            self.batch[line] = dict(item, descricao=name, venda=amount)
            self.products.set(str(line), 'name', name or item['codigo_barras'])
            popup.destroy()
            self.edit_button.focus_set()
            self.page_index = 0
            self.render_preview(line)

        self.window.button(actions, 'Aplicar à etiqueta', apply, True).pack(side='right')
        description.bind('<Return>', apply)
        sale.bind('<Return>', apply)
        popup.bind('<Escape>', lambda event: self.cancel_dialog(popup))
        popup.grab_set()
        description.focus_set()

    def reset_preview(self, event=None):
        self.page_index = 0
        self.render_preview()

    def change_page(self, delta):
        self.page_index += delta
        self.render_preview()

    def render_preview(self, show_line=None):
        model = LABEL_MODELS[self.model_picker.current()]
        self.preview_model = model
        _, width, _, columns, gap, _ = model
        selected = self.selected_line() if self.selected_only.get() else None
        entries = [(line, item, self.copies[line]) for line, item in self.batch.items()
                   if self.copies[line] and (not self.selected_only.get() or line == selected)]
        self.queue = LabelQueue(entries, columns, self.by_product.get())
        queue = self.queue
        if show_line is not None:
            for index, (line, _, _) in enumerate(entries):
                if line == show_line:
                    start = queue.ends[index - 1] if index else 0
                    self.page_index = start if queue.by_product else start // columns
                    break
        self.error_text.set('')
        self.canvas.delete('all')
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.canvas.configure(scrollregion=(0, 0, 0, 0))
        self.photo = None
        self.print_button.configure(state='disabled')
        self.save_job_button.configure(state='disabled')
        self.previous.configure(state='normal' if self.page_index > 0 else 'disabled')
        self.next.configure(state='normal' if self.page_index + 1 < queue.pages else 'disabled')
        width_mm, height_mm = label_paper(model)
        if not queue.pages:
            self.page_text.set('')
            self.summary.set('Abra uma planilha para montar a prévia.' if not self.batch else
                             'Nenhuma etiqueta no recorte. Confira o produto e a quantidade de cópias.')
            return
        self.summary.set('{} etiqueta(s) · {} × {} mm por fileira'.format(queue.total, width_mm, height_mm))
        self.page_text.set('Fileira {} de {}'.format(self.page_index + 1, queue.pages))
        w, h = width_mm * LABEL_DOTS_MM, height_mm * LABEL_DOTS_MM
        errors = []
        try:
            with LabelSurface(LabelGDI(), w, h) as surface:
                for slot, (line, item, _) in enumerate(queue.page(self.page_index)):
                    try:
                        draw_product_label(surface, model, slot, item, paint=False)
                        draw_product_label(surface, model, slot, item)
                    except ValueError as error:
                        message = 'Linha {}: {}'.format(line, error)
                        if message not in errors:
                            errors.append(message)
                self.photo = surface.preview_image(self.root).subsample(2)
        except OSError as error:
            self.error_text.set(str(error))
            return
        padding = SPACE_SM
        self.canvas.create_image(padding, padding, image=self.photo, anchor='nw')
        for slot in range(columns):
            x = padding + slot * (width + gap) * LABEL_DOTS_MM // 2
            self.canvas.create_rectangle(x, padding, x + width * LABEL_DOTS_MM // 2 - 1,
                                         padding + h // 2 - 1, outline=C['border'])
        self.canvas.configure(scrollregion=(0, 0, w // 2 + 2 * padding, h // 2 + 2 * padding))
        if errors:
            self.error_text.set('\n'.join(errors))
        elif not self.printing:
            self.print_button.configure(state='normal')
            self.save_job_button.configure(state='normal')

    def choose_printer(self):
        if self.printing or not self.queue.pages or self.error_text.get():
            return
        try:
            import win32print
            printers = list_printers()
            if not printers:
                raise ValueError('Nenhuma impressora instalada no Windows.')
            try:
                default = win32print.GetDefaultPrinter()
            except Exception:
                default = ''
        except Exception as error:
            messagebox.showerror('Impressoras', str(error), parent=self.root)
            return
        model, queue = self.preview_model, self.queue
        popup = tk.Toplevel(self.root)
        popup.title('Imprimir etiquetas')
        popup.transient(self.root)
        popup.resizable(False, False)
        panel = tk.Frame(popup, bg=C['surface'], padx=SPACE_LG, pady=SPACE_LG)
        panel.pack(fill='both', expand=True)
        self.window.label(panel, '{} etiqueta(s) em {} fileira(s)'.format(queue.total, queue.pages),
                          13, True).pack(anchor='w')
        width, height = label_paper(model)
        self.window.label(panel, '{} · mídia de {} × {} mm'.format(model[0], width, height),
                          color=C['muted']).pack(anchor='w', pady=(2, SPACE_SM))
        self.window.label(panel, 'Envio direto à impressora pelo Windows.',
                          color=C['muted']).pack(anchor='w', pady=(0, SPACE_SM))
        self.window.label(panel, 'Impressora').pack(anchor='w')
        picker = ttk.Combobox(panel, values=printers, state='normal', width=43)
        preferred = self.window.settings['label_printer'].strip()
        match = next((name for name in printers if name.lower() == preferred.lower()), None)
        if match is None and preferred:
            matches = [name for name in printers if preferred.lower() in name.lower()]
            if len(matches) == 1:
                match = matches[0]
        if match is None and preferred == DEFAULT_LABEL_PRINTER:
            matches = [name for name in printers if name.lower().startswith('zdesigner tlp 2844')]
            if len(matches) == 1:
                match = matches[0]
        picker.set(match or preferred or (default if default in printers else ''))
        picker.pack(fill='x', pady=(2, SPACE_MD))
        buttons = tk.Frame(panel, bg=C['surface'])
        buttons.pack(fill='x')
        self.window.button(buttons, 'Cancelar', popup.destroy).pack(side='left')

        def submit():
            printer = picker.get().strip()
            if not printer:
                messagebox.showerror('Impressoras', 'Informe o nome da impressora.', parent=popup)
                return
            popup.destroy()
            self.send(printer, model, queue)

        self.window.button(buttons, 'Enviar para impressão', submit, True).pack(side='right')
        popup.bind('<Escape>', lambda event: self.cancel_dialog(popup))
        popup.grab_set()
        picker.focus_set()

    @staticmethod
    def cancel_dialog(popup):
        popup.destroy()
        return 'break'

    def send(self, printer, model, queue):
        self.printing = True
        readonly = (self.load_button, self.copy_entry, self.apply_button,
                    self.minus_button, self.plus_button, self.edit_button,
                    self.model_picker, self.single_button, self.separate_button,
                    self.previous, self.next, self.print_button, self.open_job_button,
                    self.save_job_button)
        for control in readonly:
            control.configure(state='disabled')
        self.window.feedback('Preparando etiquetas e enviando à impressora…')

        def work():
            try:
                print_label_queue(printer, model, queue)
            except Exception as error:
                self.result.put(str(error))
            else:
                self.result.put(None)

        def check():
            try:
                error = self.result.get_nowait()
            except Empty:
                self.root.after(100, check)
                return
            self.printing = False
            for control in readonly:
                control.configure(state='readonly' if control is self.model_picker else 'normal')
            self.select_product(refresh=False)
            self.render_preview()
            if error:
                self.window.feedback('Confira a impressão das etiquetas.', 'failure')
                messagebox.showerror('Impressão de etiquetas', error, parent=self.root)
            else:
                self.window.feedback('{} etiqueta(s) enviada(s) para {}.'.format(queue.total, printer),
                                     'success')

        Thread(target=work, daemon=True).start()
        self.root.after(100, check)




class CadastroWindow:
    def __init__(self, root, private_fonts=0):
        self.root = root
        root.title('SilviaStore | Cadastro Mobility 5.0.10')
        root.configure(bg=C['bg'])
        width = min(1320, root.winfo_screenwidth()-50)
        height = min(860, root.winfo_screenheight()-100)
        root.geometry('{}x{}'.format(width,height))
        root.minsize(760, 500)
        self.events = Queue(); self.decision = Queue()
        self.running = False; self.reviewing = False
        self.stop_event = Event()
        self.mode = tk.StringVar(root, 'manual')
        self.settings = load_settings(settings_path())
        self.progress_animation = None
        self.progress_target = 0
        self.progress_window = None
        self.nav_animation = None
        installed = {family.lower(): family for family in font.families(root)}
        native_font = installed.get('segoe ui') or font.Font(root=root, name='TkDefaultFont',
                                                           exists=True).actual('family')
        self.body_font = installed.get('inter', native_font)
        self.heading_font = installed.get('inter tight', self.body_font)
        self.icon_scale = root.winfo_fpixels('1i') / 96
        self.excel = None; self.batch = []; self.states = {}; self.active_line = None
        self.profile = None; self.log_path = None; self.report_path = None
        try:
            self.reference = ncm_reference()
        except (OSError, ValueError):
            self.reference = NCM_STARTER, 'Seleção inicial · reimporte o JSON oficial para atualizar'
        self.live_results = tk.StringVar(root)
        self.status = tk.StringVar(root, 'Abra um Excel para começar.')
        self.recent_events = []
        self.profile_var = tk.StringVar(root, 'Integrado · novos habilitados')
        self.row_details = {}
        self.items_by_line = {}
        self.setup_style()
        self.root.report_callback_exception = self.callback_error

        top = tk.Frame(root, bg=C['nav'], highlightbackground=C['border'], highlightcolor=C['border'], highlightthickness=1)
        top.pack(fill='x')
        self.brand_mark = control_image(root, C['mark'], C['mark'], C['nav'], radius=13, size=40)
        tk.Label(top,text='S',image=self.brand_mark,compound='center',font=(self.heading_font,16,'bold'),
                 bg=C['nav'],fg=C['mark_ink'],bd=0).pack(side='left',padx=(SPACE_LG,SPACE_MD),pady=SPACE_SM)
        brand = tk.Frame(top,bg=C['nav']); brand.pack(side='left',pady=8)
        self.label(brand,'SilviaStore',16,True,bg=C['nav']).pack(anchor='w')
        self.label(brand, 'Cadastro Mobility', 10, color=C['muted'], bg=C['nav']).pack(anchor='w')
        self.stop = self.button(top, 'Parar lote', self.request_stop, tone='danger',
                                background=C['nav'], icon='stop')
        self.stop.pack(side='right', padx=SPACE_LG)
        self.stop.configure(state='disabled')
        self.modes = tk.Frame(top, bg=C['nav'])
        self.mode_buttons = []
        for value, title, icon in (('manual', 'Com confirmação', 'check'),
                                   ('automatic', 'Sem confirmação', 'auto')):
            control = ttk.Radiobutton(self.modes, text=' ' + title, value=value, variable=self.mode,
                                     takefocus=True, command=self.update_mode,
                                     style='Segment.Mobility.TRadiobutton', compound='left',
                                     image=self.icon(icon))
            control.pack(side='left', padx=(0, 4))
            self.mode_buttons.append(control)

        self.footer = tk.Frame(root, bg=C['blue_bg'])
        self.footer.pack(fill='x', side='bottom')
        self.footer_label = self.label(self.footer, variable=self.status, size=10,
                                       color=C['accent'], bg=C['blue_bg'], wraplength=width-48,
                                       padx=16, pady=8)
        self.footer_label.pack(fill='x')
        self.footer_label.bind('<Configure>',
                               lambda event: self.footer_label.configure(wraplength=max(100, event.width-32)))

        nav = tk.Frame(root, bg=C['nav'])
        nav.pack(fill='x')
        nav_inner = tk.Frame(nav, bg=C['nav'])
        nav_inner.pack(fill='x', padx=24, pady=(SPACE_SM, 0))
        self.workspace = tk.StringVar(root, 'Cadastro')
        self.workspace_tabs = ('Cadastro', 'Etiquetas', 'Resultados', 'Configurações')
        self.tab_controls = {}
        for index, (name, icon) in enumerate(zip(self.workspace_tabs, ('box', 'tag', 'chart', 'settings'))):
            nav_inner.columnconfigure(index, weight=1, uniform='tab')
            control = ttk.Radiobutton(nav_inner, text='  ' + name, value=name, variable=self.workspace,
                                      style='Segment.Mobility.TRadiobutton', takefocus=True,
                                      command=lambda tab=name: self.switch_workspace(tab),
                                      compound='left', image=self.icon(icon))
            control.grid(row=0, column=index, sticky='ew', padx=2)
            self.tab_controls[name] = control
            root.bind('<Control-Key-{}>'.format(index + 1),
                      lambda event, tab=name: self.switch_workspace(tab))
        self.nav_track = tk.Frame(nav_inner, bg=C['border'], height=3)
        self.nav_track.grid(row=1, column=0, columnspan=len(self.workspace_tabs), sticky='ew',
                            pady=(4, 0))
        self.nav_indicator = tk.Frame(self.nav_track, bg=C['accent'])
        self.nav_track.bind('<Configure>', lambda event: self.move_indicator(animate=False))

        body = tk.Frame(root, bg=C['bg'])
        body.pack(fill='both', expand=True, padx=24, pady=SPACE_MD)
        self.page_order = ('Planilha', 'Conferência', 'Cadastro')
        self.cadastro_page = 'Planilha'
        self.steps = tk.Frame(body, bg=C['bg'])
        self.step_labels = {}
        for index, (name, title) in enumerate(zip(self.page_order,
                                                   ('Planilha', 'Conferência', 'Gravação'))):
            self.steps.columnconfigure(index, weight=1, uniform='step')
            label = self.label(self.steps, '{}   {}'.format(index + 1, title), 10, True,
                               anchor='center', padx=8, pady=6)
            label.grid(row=0, column=index, sticky='ew', padx=(0, 4))
            self.step_labels[name] = label
        self.page_title = tk.StringVar(root)
        self.heading = self.label(body, variable=self.page_title, size=24, bold=True, bg=C['bg'])
        self.heading.pack(anchor='w')
        self.subtitle = self.label(body, color=C['muted'], bg=C['bg'], size=10)
        self.subtitle.pack(anchor='w', pady=(1, SPACE_MD))
        self.page_shell = tk.Frame(body, bg=C['bg'])
        self.page_shell.pack(fill='both', expand=True)
        self.page_shell.columnconfigure(0, weight=1)
        self.page_shell.rowconfigure(0, weight=1)
        self.page_area = tk.Frame(self.page_shell, bg=C['bg'])
        self.page_area.grid(row=0, column=0, sticky='nsew')
        self.pages = {name: tk.Frame(self.page_area, bg=C['bg'])
                      for name in self.page_order + ('Resultado', 'Etiquetas', 'Configurações')}
        self.labels_tab = LabelTab(self, self.pages['Etiquetas'])
        self.current_page = None
        self.build_batch_sidebar()
        self.page_shell.bind('<Configure>', self.layout_sidebar)

        sheet = self.pages['Planilha']
        imports = tk.Frame(sheet, bg=C['bg'])
        imports.pack(fill='x', pady=(0, SPACE_MD))
        imports.columnconfigure(0, weight=1, uniform='source')
        imports.columnconfigure(1, weight=1, uniform='source')
        upload = self.entry_card(imports, 0, 'file', 'Importar planilha', 'Abra a aba Produtos de um arquivo .xlsx.')
        self.open_excel = self.button(upload, 'Abrir Excel', self.load, True, icon='folder')
        self.open_excel.pack(side='left')
        prepare = self.entry_card(imports, 1, 'grid', 'Preparar planilha', 'Preencha no editor ou use o modelo do Excel.')
        self.button(prepare, 'Novo no editor', self.open_editor).pack(side='left')
        self.button(prepare, 'Baixar modelo', self.create, icon='download').pack(side='left', padx=(SPACE_SM, 0))

        self.sheet_path = tk.StringVar(root, 'Nenhuma planilha carregada')
        sheet_overview = self.card(sheet)
        sheet_overview.pack(fill='both', expand=True)
        self.sheet_content = tk.Frame(sheet_overview, bg=C['surface'])
        self.sheet_content.pack(fill='both', expand=True, padx=SPACE_MD, pady=SPACE_SM)
        sheet_heading = tk.Frame(self.sheet_content, bg=C['surface'])
        sheet_heading.pack(fill='x', pady=(0, SPACE_SM))
        self.icon_title(sheet_heading, 'grid', 'Planilha de produtos').pack(side='left')
        self.sheet_continue = self.button(sheet_heading, 'Conferir lote', self.return_to_batch, icon='next')
        self.sheet_hint = self.label(self.sheet_content, variable=self.sheet_path, color=C['muted'])
        self.sheet_hint.pack(side='bottom', anchor='w', pady=(4, 0))

        check = self.pages['Conferência']
        self.check_info = tk.StringVar(root)
        file_label = self.label(check, variable=self.check_info, bg=C['bg'], bold=True)
        file_label.pack(fill='x', pady=(0, 6))
        file_label.bind('<Configure>', lambda event: file_label.configure(wraplength=event.width))
        self.mode_hint = tk.StringVar(root)
        mode_label = self.label(check, variable=self.mode_hint, size=9, color=C['muted'], bg=C['bg'])
        mode_label.pack(fill='x', pady=(0, SPACE_SM))
        mode_label.bind('<Configure>', lambda event: mode_label.configure(wraplength=event.width))
        check_actions = tk.Frame(check, bg=C['bg'])
        check_actions.pack(fill='x', side='bottom', pady=(8, 0))
        self.button(check_actions, 'Voltar', lambda: self.show_page('Planilha', self.open_excel),
                    background=C['bg'], icon='back').pack(side='left')
        self.start = self.button(check_actions, 'Iniciar gravação', self.run, True,
                                 background=C['bg'], icon='next')
        self.start.pack(side='right')
        self.check_table = self.make_table(self.page_area, False)
        self.start.configure(state='disabled')

        running = self.pages['Cadastro']
        live = self.card(running)
        self.live_card = live
        live.pack(fill='x')
        self.current_item = tk.StringVar(root)
        self.live_stage = tk.StringVar(root)
        self.label(live, variable=self.current_item, size=16, bold=True).pack(anchor='w', padx=16, pady=(12, 4))
        stage_label = self.label(live, variable=self.live_stage, color=C['muted'], justify='left')
        stage_label.pack(fill='x', padx=16)
        stage_label.bind('<Configure>', lambda event: stage_label.configure(wraplength=event.width))
        progress_header = tk.Frame(live, bg=C['surface'])
        progress_header.pack(fill='x', padx=16, pady=(8, 2))
        self.label(progress_header, variable=self.live_results, color=C['muted']).pack(side='left')
        self.button(progress_header, 'Ver resultados', self.view_results).pack(side='right')
        self.pause_correction = self.button(progress_header, 'Pausar para corrigir', self.request_correction)
        self.bar = ttk.Progressbar(live, style='Mobility.Horizontal.TProgressbar', maximum=100)
        self.bar.pack(fill='x', padx=16, pady=(0, 12))

        self.review_panel = Panel(running, C['amber_bg'], C['border'], C['bg'])
        self.review_title = tk.StringVar(root)
        self.label(self.review_panel, size=13, bold=True, color=C['amber'], bg=C['amber_bg'],
                   variable=self.review_title).pack(anchor='w', padx=16, pady=(10, 2))
        review_actions = tk.Frame(self.review_panel, bg=C['amber_bg'])
        review_actions.pack(side='bottom', fill='x', padx=16, pady=SPACE_SM)
        review_content = tk.Frame(self.review_panel, bg=C['amber_bg'])
        review_content.pack(fill='both', expand=True, padx=16)
        self.review_box = tk.Text(review_content, height=7, wrap='word', font=(self.body_font, 10),
                                  bg=C['amber_bg'], fg=C['text'], relief='flat', state='disabled')
        review_scroll = ttk.Scrollbar(review_content, command=self.review_box.yview)
        self.review_box.configure(yscrollcommand=review_scroll.set)
        review_scroll.pack(side='right', fill='y')
        self.review_box.pack(side='left', fill='both', expand=True)
        self.review_checked = tk.BooleanVar(root, False)
        self.review_approve = tk.Checkbutton(review_actions, variable=self.review_checked,
                                             command=self.answer, bg=C['amber_bg'], fg=C['text'],
                                             activebackground=C['amber_bg'], activeforeground=C['text'],
                                             font=(self.body_font, 10), anchor='w', takefocus=True)
        self.review_approve.configure(justify='left')
        self.review_approve.bind('<Configure>', lambda event: self.review_approve.configure(
            wraplength=max(100, event.width - 28)))
        self.review_approve.pack(fill='x')

        result = self.pages['Resultado']
        metrics = tk.Frame(result, bg=C['bg'])
        metrics.pack(fill='x', pady=(0, SPACE_SM))
        self.metrics = []
        for index, (title, ink, fill) in enumerate((
                ('Confirmados', 'success', 'green_bg'), ('Pendentes', 'accent', 'blue_bg'),
                ('Falhas', 'danger', 'red_bg'), ('A conferir', 'amber', 'amber_bg'))):
            metrics.columnconfigure(index, weight=1, uniform='metric')
            card = Panel(metrics, C[fill], C['border'], C['bg'])
            card.grid(row=0, column=index, sticky='ew', padx=(0, 6))
            number = tk.StringVar(root, '0')
            self.metrics.append(number)
            self.label(card, variable=number, size=17, bold=True, color=C[ink],
                       bg=C[fill]).pack(anchor='w', padx=12, pady=(5, 0))
            self.label(card, title, 9, color=C[ink], bg=C[fill]).pack(anchor='w', padx=12, pady=(0, 6))
        result_actions = tk.Frame(result, bg=C['bg'])
        result_actions.pack(fill='x', side='bottom', pady=(8, 0))
        self.result_back = self.button(result_actions, 'Outra planilha', self.result_return, background=C['bg'])
        self.result_back.pack(side='left')
        self.open_report = self.button(result_actions, 'Relatório Excel', self.show_report,
                                       background=C['bg'])
        self.open_report.pack(side='left', padx=8)
        self.open_report.configure(state='disabled')
        self.open_log = self.button(result_actions, 'Log técnico', self.show_log, background=C['bg'])
        self.open_log.pack(side='left', padx=(0, 8))
        self.open_log.configure(state='disabled')
        self.revert_button = self.button(result_actions, 'Reverter lote', self.start_revert,
                                         tone='danger', background=C['bg'])
        self.revert_button.pack(side='left', padx=(0, 8))
        self.revert_button.configure(state='disabled')
        self.resolve_button = self.button(result_actions, 'Resolver linha', self.review_uncertain,
                                          background=C['bg'])
        self.resolve_button.pack(side='left')
        self.resolve_button.configure(state='disabled')
        self.resume_button = self.button(result_actions, 'Retomar pendentes', lambda: self.run(True),
                                         True, background=C['bg'])
        self.resume_button.pack(side='right')
        self.resume_button.configure(state='disabled')
        self.result_detail = tk.StringVar(root)
        detail = self.label(result, variable=self.result_detail, bg=C['bg'], color=C['muted'])
        detail.pack(side='bottom', fill='x', pady=(6, 0))
        detail.bind('<Configure>', lambda event: detail.configure(wraplength=event.width))
        self.table = self.make_table(result, True)
        self.build_settings(private_fonts)
        self.update_mode()
        self.show_page('Planilha', self.open_excel)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind('<Escape>', lambda event:self.request_stop())
        self.poll_job = root.after(80,self.poll)
        if EXCEL_ERROR is not None:
            self.feedback('Dependência Excel indisponível: '+EXCEL_ERROR,'failure')

    def show_page(self, name, focus=None):
        if name != self.current_page:
            self.check_frame.pack_forget()
            if self.current_page is not None:
                self.pages[self.current_page].pack_forget()
            self.current_page = name
            self.pages[name].pack(fill='both', expand=True)
            table_host = self.pages['Conferência'] if name == 'Conferência' else self.sheet_content
            if name == 'Conferência' or (name == 'Planilha' and self.batch):
                self.check_frame.pack(in_=table_host, fill='both', expand=True)
        self.layout_sidebar()
        in_cadastro = name in self.page_order
        if in_cadastro:
            self.cadastro_page = name
            self.steps.pack(fill='x', pady=(0, SPACE_MD), before=self.heading)
            self.modes.pack(side='right')
            tab = 'Cadastro'
        else:
            self.steps.pack_forget()
            self.modes.pack_forget()
            tab = 'Resultados' if name == 'Resultado' else name
        self.workspace.set(tab)
        self.move_indicator()
        for step, label in self.step_labels.items():
            current = step == name
            label.configure(bg=C['blue_bg'] if current else C['surface'],
                            fg=C['selected_ink'] if current else C['muted'])
        self.page_title.set({
            'Planilha': 'Entrada de produtos',
            'Conferência': 'Conferir lote',
            'Cadastro': 'Cadastrar produtos',
            'Resultado': 'Resultado do lote',
            'Etiquetas': 'Etiquetas de produtos',
            'Configurações': 'Configurações',
        }[name])
        icon, subtitle = {
            'Planilha': ('box', 'Importe ou prepare a planilha com os produtos do lote.'),
            'Conferência': ('check', 'Revise os dados antes de iniciar a gravação no Mobility.'),
            'Cadastro': ('box', 'Acompanhe o produto atual e as confirmações do lote.'),
            'Resultado': ('chart', 'Veja o que foi gravado e as linhas que precisam de atenção.'),
            'Etiquetas': ('tag', 'Escolha o modelo e confira a prévia antes de imprimir.'),
            'Configurações': ('settings', 'Gerencie o perfil, a impressão e a aparência.'),
        }[name]
        self.heading.configure(image=self.icon(icon, size=26), compound='left')
        self.subtitle.configure(text=subtitle)
        if focus is not None:
            focus.focus_set()

    def entry_card(self, parent, column, icon, title, description):
        panel = self.card(parent)
        panel.grid(row=0, column=column, sticky='nsew',
                   padx=(0, SPACE_SM) if column == 0 else (SPACE_SM, 0))
        content = tk.Frame(panel, bg=C['surface'])
        content.pack(fill='both', expand=True, padx=SPACE_MD, pady=SPACE_MD)
        self.icon_title(content, icon, title).pack(anchor='w')
        self.label(content, description, color=C['muted'], size=9).pack(anchor='w', pady=(2, SPACE_SM))
        actions = tk.Frame(content, bg=C['surface'])
        actions.pack(fill='x', side='bottom')
        return actions

    def build_batch_sidebar(self):
        self.batch_sidebar = self.card(self.page_shell)
        self.batch_sidebar.configure(width=286)
        self.batch_sidebar.pack_propagate(False)
        content = tk.Frame(self.batch_sidebar, bg=C['surface'])
        content.pack(fill='both', expand=True, padx=SPACE_MD, pady=SPACE_MD)
        self.icon_title(content, 'chart', 'Resumo do lote').pack(anchor='w', pady=(0, SPACE_MD))

        metrics = tk.Frame(content, bg=C['surface'])
        metrics.pack(fill='x')
        self.batch_metrics = []
        for index, (title, fill, ink) in enumerate((
                ('Pendentes', 'blue_bg', 'selected_ink'),
                ('Gravados', 'green_bg', 'success'),
                ('Com falha', 'red_bg', 'danger'))):
            metrics.columnconfigure(index, weight=1, uniform='summary')
            tile = Panel(metrics, C[fill], C[fill], C['surface'])
            tile.grid(row=0, column=index, sticky='ew', padx=(0, 5) if index < 2 else 0)
            amount = tk.StringVar(self.root, '0')
            self.batch_metrics.append(amount)
            self.label(tile, variable=amount, size=17, bold=True, color=C[ink], bg=C[fill],
                       anchor='center').pack(fill='x', pady=(5, 0))
            self.label(tile, title, size=9, color=C[ink], bg=C[fill], anchor='center').pack(
                fill='x', pady=(0, 6))

        self.batch_bar = ttk.Progressbar(content, style='Mobility.Horizontal.TProgressbar', maximum=100)
        self.batch_bar.pack(fill='x', pady=(SPACE_MD, 4))
        self.batch_status = tk.StringVar(self.root, 'Aguardando planilha')
        self.label(content, variable=self.batch_status, size=9, color=C['muted'],
                   wraplength=252).pack(anchor='w')

        self.activity = tk.Frame(content, bg=C['surface'])
        tk.Frame(self.activity, bg=C['border'], height=1).pack(fill='x', pady=(SPACE_MD, SPACE_SM))
        self.label(self.activity, 'Últimos registros', size=11, bold=True).pack(anchor='w')
        self.activity_labels = []
        for _ in range(3):
            label = self.label(self.activity, size=9, color=C['muted'], wraplength=250)
            label.pack(fill='x', pady=(5, 0))
            self.activity_labels.append(label)
        self.activity_labels[0].configure(text='A atividade do lote aparece aqui.')

    def layout_sidebar(self, event=None):
        width = self.page_shell.winfo_width()
        height = self.page_shell.winfo_height()
        if self.current_page in self.page_order and width >= 952:
            self.batch_sidebar.grid(row=0, column=1, sticky='ns', padx=(SPACE_MD, 0))
        else:
            self.batch_sidebar.grid_remove()
        if height >= 325:
            self.activity.pack(fill='x')
        else:
            self.activity.pack_forget()
        if self.current_page == 'Cadastro':
            self.layout_review(height)

    def layout_review(self, height):
        if self.reviewing:
            if height < 350:
                self.live_card.pack_forget()
            elif not self.live_card.winfo_manager():
                self.live_card.pack(fill='x', before=self.review_panel)
            if not self.review_panel.winfo_manager():
                self.review_panel.pack(fill='both', expand=True, pady=(SPACE_SM, 0))
        else:
            self.review_panel.pack_forget()
            self.live_card.pack(fill='x')

    def record_activity(self, message):
        self.recent_events.insert(0, '{}   {}'.format(time.strftime('%H:%M'), message))
        del self.recent_events[len(self.activity_labels):]
        for index, label in enumerate(self.activity_labels):
            label.configure(text=self.recent_events[index] if index < len(self.recent_events) else '')

    def return_to_batch(self):
        if self.start.instate(['disabled']):
            self.view_results()
        else:
            self.show_page('Conferência', self.start)

    def switch_workspace(self, tab):
        if self.running and tab not in ('Cadastro', 'Resultados'):
            return
        if tab == 'Cadastro':
            self.show_page(self.cadastro_page)
        elif tab == 'Resultados':
            self.view_results()
        else:
            self.show_page(tab)
            if tab == 'Etiquetas':
                self.labels_tab.refresh()
        self.tab_controls[tab].focus_set()

    def motion_enabled(self):
        return not self.settings['reduce_motion'] and client_animation_enabled()

    def move_indicator(self, animate=True):
        if self.nav_animation is not None:
            self.root.after_cancel(self.nav_animation)
            self.nav_animation = None
        width = self.nav_track.winfo_width()
        if width < 2:
            return
        index = self.workspace_tabs.index(self.workspace.get())
        start = self.nav_indicator.winfo_x()
        target = round(index * width / len(self.workspace_tabs))
        indicator_width = round((index + 1) * width / len(self.workspace_tabs)) - target
        began = time.monotonic()

        def frame():
            self.nav_animation = None
            elapsed = (time.monotonic() - began) / MOTION_FAST
            if elapsed >= 1 or not animate or start == target or not self.motion_enabled():
                self.nav_indicator.place(x=target, width=indicator_width, relheight=1)
                return
            x = start + (target - start) * motion_ease_enter(elapsed)
            self.nav_indicator.place(x=round(x), width=indicator_width, relheight=1)
            self.nav_animation = self.root.after(16, frame)

        frame()

    def section(self, parent, title):
        card = self.card(parent)
        card.pack(fill='x', pady=(SPACE_SM, 0))
        content = tk.Frame(card, bg=C['surface'])
        content.pack(fill='x', padx=SPACE_LG, pady=SPACE_MD)
        self.label(content, title, 13, True).pack(anchor='w', pady=(0, 4))
        return content

    def build_settings(self, private_fonts):
        page = self.pages['Configurações']
        profile = self.section(page, 'Perfil do Mobility')
        profile_row = tk.Frame(profile, bg=C['surface'])
        profile_row.pack(fill='x')
        self.label(profile_row, variable=self.profile_var, color=C['muted']).pack(
            side='left', fill='x', expand=True)
        self.button(profile_row, 'Usar integrado', self.reset_profile).pack(side='right')
        self.button(profile_row, 'Selecionar perfil', self.choose_profile).pack(
            side='right', padx=(0, SPACE_SM))

        labels = self.section(page, 'Impressão de etiquetas')
        self.preferred_model = tk.StringVar(self.root, self.settings['label_model'])
        self.preferred_grouping = tk.BooleanVar(self.root, self.settings['labels_by_product'])
        label_row = tk.Frame(labels, bg=C['surface'])
        label_row.pack(fill='x')
        self.label(label_row, 'Modelo padrão').pack(side='left', padx=(0, SPACE_SM))
        ttk.Combobox(label_row, state='readonly', textvariable=self.preferred_model,
                     values=tuple(model[0] for model in LABEL_MODELS), width=19).pack(side='left')
        ttk.Checkbutton(label_row, text='Começar uma fileira por produto',
                        variable=self.preferred_grouping).pack(side='left', padx=SPACE_LG)

        printer_row = tk.Frame(labels, bg=C['surface'])
        printer_row.pack(fill='x', pady=(SPACE_SM, 0))
        self.label(printer_row, 'Impressora padrão').pack(side='left', padx=(0, SPACE_SM))
        self.preferred_printer = tk.StringVar(self.root, self.settings['label_printer'])
        printer_picker = ttk.Combobox(printer_row, textvariable=self.preferred_printer, width=35)
        printer_picker.pack(side='left', fill='x', expand=True)

        def refresh_printers(notify=False):
            try:
                names = list_printers()
            except Exception as error:
                self.feedback('Não foi possível listar impressoras: {}'.format(error), 'failure')
                return
            printer_picker.configure(values=names)
            if notify:
                if names:
                    self.feedback('{} impressora(s) encontrada(s).'.format(len(names)), 'success')
                else:
                    self.feedback('Nenhuma impressora instalada no Windows.', 'warning')

        printer_picker.configure(postcommand=refresh_printers)
        self.button(printer_row, 'Atualizar lista', lambda: refresh_printers(notify=True)).pack(
            side='right', padx=(SPACE_SM, 0))

        appearance = self.section(page, 'Aparência')
        self.reduce_motion = tk.BooleanVar(self.root, self.settings['reduce_motion'])
        ttk.Checkbutton(appearance, text='Reduzir movimento',
                        variable=self.reduce_motion).pack(anchor='w')
        font_status = 'Corpo · {}     Títulos · {}'.format(self.body_font, self.heading_font)
        if private_fonts:
            font_status += '     |     {} fontes carregadas de arquivos locais'.format(private_fonts)
        self.label(appearance, font_status, size=9, color=C['muted']).pack(
            anchor='w', pady=(4, 0))
        self.button(page, 'Salvar preferências', self.apply_preferences, True,
                    background=C['bg']).pack(anchor='e', pady=(SPACE_SM, 0))

    def apply_preferences(self):
        settings = {'label_model': self.preferred_model.get(),
                    'labels_by_product': self.preferred_grouping.get(),
                    'reduce_motion': self.reduce_motion.get(),
                    'label_printer': self.preferred_printer.get().strip()}
        try:
            save_json_atomically(settings_path(), settings)
        except OSError as error:
            self.feedback('Não foi possível salvar as preferências. {}'.format(error), 'failure')
            return
        previous = self.settings
        self.settings = settings
        changed = False
        for key, variable in (('label_model', self.labels_tab.model),
                              ('labels_by_product', self.labels_tab.by_product)):
            if settings[key] != previous[key] and not self.labels_tab.opened_job:
                variable.set(settings[key])
                changed = True
        if changed and self.labels_tab.batch is not None and not self.labels_tab.printing:
            self.labels_tab.reset_preview()
        self.move_indicator(animate=False)
        if not self.motion_enabled() and self.progress_animation is not None:
            self.root.after_cancel(self.progress_animation)
            self.progress_animation = None
            self.bar['value'] = self.progress_target
            self.batch_bar['value'] = self.progress_target
        self.feedback('Preferências salvas.', 'success')

    def reset_profile(self):
        self.profile = None
        self.profile_var.set('Integrado · novos habilitados')
        self.update_mode()
        self.feedback('Perfil integrado selecionado.', 'success')

    def new_sheet(self):
        self.show_page('Planilha', self.open_excel)
        self.feedback('Abra uma planilha para começar.')

    def open_editor(self):
        if not self.running:
            ProductEditor(self)

    def view_results(self):
        self.result_back.configure(text='Voltar ao cadastro' if self.running else 'Outra planilha')
        self.show_page('Resultado', self.table)
        self.show_row_detail()

    def result_return(self):
        if self.running:
            self.show_page('Cadastro', self.review_approve if self.reviewing else self.stop)
        else:
            self.new_sheet()

    def make_table(self, parent, result):
        frame = self.card(parent)
        if result:
            frame.pack(fill='both', expand=True)
        else:
            self.check_frame = frame
        inset = tk.Frame(frame, bg=C['surface'])
        inset.pack(fill='both', expand=True, padx=10, pady=10)
        inset.columnconfigure(0, weight=1)
        inset.rowconfigure(0, weight=1)
        fields = (('etapa', 'linha', 'codigo_barras', 'descricao', 'motivo') if result else
                  ('linha', 'confirmado') + tuple(FIELDS))
        display = (fields if result else
                   ('linha', 'descricao', 'codigo_barras', 'grupo', 'ncm', 'venda',
                    'confirmado', 'quantidade', 'compra'))
        table = ttk.Treeview(inset, columns=fields, show='headings', height=5,
                             displaycolumns=display, selectmode='browse', style='Mobility.Treeview')
        labels = {'etapa': ('Status', 145), 'linha': ('#', 35),
                  'confirmado': ('Status', 114), 'motivo': ('Resultado / motivo', 260)}
        labels.update({key: (label.replace(' *', ''), max(100, min(245, width * 6)))
                       for key, (label, width) in FIELDS.items()})
        labels.update({'descricao': ('Descrição', 184), 'codigo_barras': ('Código de barras', 137),
                       'grupo': ('Grupo', 105), 'ncm': ('NCM', 81), 'venda': ('Preço de venda', 107),
                       'quantidade': ('Qtd. comprada', 105), 'compra': ('Custo com impostos', 145)})
        for key in fields:
            title, width = labels[key]
            table.heading(key, text=title)
            anchor = 'center' if key == 'linha' else 'e' if key in ('venda', 'compra', 'quantidade') else 'w'
            table.column(key, width=width, minwidth=min(45, width), anchor=anchor,
                         stretch=(key == ('motivo' if result else 'descricao')))
        vertical = ttk.Scrollbar(inset, orient='vertical', command=table.yview)
        horizontal = ttk.Scrollbar(inset, orient='horizontal', command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        table.tag_configure('success', background=C['green_bg'], foreground=C['success'])
        table.tag_configure('uncertain', background=C['amber_bg'], foreground=C['amber'])
        table.tag_configure('review', background=C['amber_bg'], foreground=C['amber'])
        table.tag_configure('active', background=C['blue_bg'], foreground=C['selected_ink'])
        table.tag_configure('failure', background=C['red_bg'], foreground=C['danger'])
        table.tag_configure('alternate', background=C['nav'])
        if result:
            table.bind('<<TreeviewSelect>>', self.show_row_detail)
        return table

    def show_row_detail(self, event=None):
        selection = self.table.selection()
        line = int(selection[0]) if selection else None
        text = self.row_details.get(line, 'Linha {}.'.format(line)) if line is not None else ''
        self.result_detail.set(text)
        resolve = not self.running and self.states.get(line) == 'uncertain'
        self.resolve_button.configure(state='normal' if resolve else 'disabled')

    def review_uncertain(self):
        selection = self.table.selection()
        if self.running or not selection:
            return
        line = int(selection[0])
        if self.states.get(line) != 'uncertain':
            return
        item = self.items_by_line[line]
        answer = messagebox.askyesnocancel(
            'Resolver linha {}'.format(line),
            'Confira no Mobility a entrada do produto {} ({} unidade(s)).\n\n'
            'A gravação desta entrada foi concluída?\n'
            'Sim: marcar como confirmado. Não: liberar nova tentativa.\n'
            'Se ainda houver dúvida, escolha Cancelar.'.format(item['codigo_barras'],
                                                                item['quantidade']),
            icon='warning', default='cancel', parent=self.root)
        if answer is None:
            return
        try:
            resolve_uncertain(self.batch, line, item, answer)
            self.restore_history()
        except (OSError, ValueError) as error:
            self.feedback(str(error), 'failure')
            return
        self.feedback('Linha {} confirmada.'.format(line) if answer else
                      'Linha {} liberada para retomar.'.format(line), 'success')

    def update_mode(self):
        automatic = self.mode.get() == 'automatic'
        pilot = self.profile is not None and self.profile.get('teste_unitario', True)
        if automatic:
            message = 'Grava e verifica sem aprovação por linha. Use Pausar para corrigir durante a execução.'
        else:
            message = 'Confira cada produto e marque a caixa da linha. O programa grava e verifica antes de seguir.'
        if pilot:
            message += ' O perfil selecionado está em teste unitário; lotes maiores exigem autorização.'
        self.mode_hint.set(message + '\nPara grupo informado por nome, selecione-o no Mobility e pressione F11.')

    def label(self,parent,text='',size=10,bold=False,color=None,bg=None,variable=None,**kw):
        family = self.heading_font if bold and size >= 11 else self.body_font
        opts=dict(font=(family,size,'bold' if bold else 'normal'),fg=color or C['text'],bg=bg or C['surface'],anchor='w',justify='left')
        opts.update(kw)
        if variable is not None: opts['textvariable']=variable
        else: opts['text']=text
        return tk.Label(parent,**opts)

    def icon(self, name, color='accent', size=18):
        size = round(size * self.icon_scale)
        key = (name, color, size)
        if key not in self.icons:
            self.icons[key] = line_icon(self.root, ICON_PATHS[name], C[color], size)
        return self.icons[key]

    def icon_title(self, parent, icon, title):
        return self.label(parent, '  ' + title, size=13, bold=True, image=self.icon(icon), compound='left')

    def button(self, parent, text, command, primary=False, tone='neutral', background=None, icon=None):
        tone = 'primary' if primary else tone
        background = background or C['surface']
        name = '{}{}.Mobility.TButton'.format(tone, background[1:])
        if name not in self.button_images:
            self.style_control(name, tone, background)
        button = ttk.Button(parent, text=text, command=command, style=name, takefocus=True)
        if icon:
            ink = {'primary': 'accent_ink', 'neutral': 'accent', 'danger': 'danger'}[tone]
            button.configure(text=' ' + text, compound='left',
                             image=(self.icon(icon, ink), 'disabled', self.icon(icon, 'muted')))
        return button

    def card(self, parent):
        return Panel(parent, C['surface'], C['border'], C['bg'])

    def style_control(self, name, tone, background):
        fills = {
            'neutral': (C['raised'], C['hover'], C['strong'], C['text']),
            'primary': (C['accent'], C['accent_hover'], C['accent'], C['accent_ink']),
            'danger': (C['red_bg'], C['red_bg'], C['danger'], C['danger']),
        }
        fill, hover, border, ink = fills[tone]
        image_colors = [
            (fill, border), (background, C['border']), (fill, C['accent']),
            (hover, border), (C['selected'], C['metric_border']), (C['selected'], C['accent']),
        ]
        images = [control_image(self.root, color, edge, background)
                  for color, edge in image_colors]
        self.button_images[name] = images
        element = name + '.surface'
        self.style.element_create(element, 'image', images[0],
                                  ('disabled', images[1]), ('focus', 'selected', images[5]),
                                  ('focus', images[2]), ('selected', images[4]),
                                  ('pressed', images[3]), ('active', images[3]),
                                  border=RADIUS_CONTROL, padding=2, sticky='nsew')
        widget = name.rsplit('.T', 1)[1]
        self.style.layout(name, [(element, {'sticky':'nsew', 'children':[
            (widget + '.padding', {'sticky':'nsew', 'children':[
                (widget + '.label', {'sticky':'nsew'})]})]})])
        self.style.configure(name, font=(self.body_font, 9, 'bold'), foreground=ink,
                             background=background, padding=(SPACE_MD, SPACE_MD))
        self.style.map(name, foreground=[('disabled', C['muted']), ('selected', C['selected_ink'])])

    def setup_style(self):
        self.style = ttk.Style(self.root)
        if 'clam' in self.style.theme_names():
            self.style.theme_use('clam')
        self.button_images = {}
        self.icons = {}
        self.style_control('Segment.Mobility.TRadiobutton', 'neutral', C['nav'])
        self.style.configure('Mobility.Treeview', font=(self.body_font,10), rowheight=29, background=C['surface'], fieldbackground=C['surface'], foreground=C['text'], borderwidth=0)
        self.style.configure('Mobility.Treeview.Heading', font=(self.body_font,9,'bold'), background=C['blue_bg'], foreground=C['text'], padding=6, relief='flat')
        self.style.map('Mobility.Treeview', background=[('selected',C['selected'])], foreground=[('selected',C['selected_ink'])])
        self.style.configure('Mobility.Horizontal.TProgressbar', background=C['accent'], troughcolor=C['raised'], bordercolor=C['raised'], lightcolor=C['accent'], darkcolor=C['accent'], thickness=9)
        for control in ('TEntry', 'TCombobox', 'TCheckbutton'):
            self.style.configure(control, font=(self.body_font, 10), foreground=C['text'],
                                 background=C['surface'], fieldbackground=C['surface'],
                                 bordercolor=C['strong'], padding=4)
            self.style.map(control, bordercolor=[('focus', C['accent'])])

    def update_progress(self, target):
        if target == self.progress_target:
            return
        self.progress_target = target
        if self.progress_animation is not None:
            self.root.after_cancel(self.progress_animation)
            self.progress_animation = None
        start = float(self.bar['value'])
        began = time.monotonic()

        def frame():
            self.progress_animation = None
            elapsed = (time.monotonic() - began) / MOTION_FAST
            if elapsed >= 1 or not self.motion_enabled():
                self.bar['value'] = target
                self.batch_bar['value'] = target
                return
            value = start + (target - start) * motion_ease_enter(elapsed)
            self.bar['value'] = value
            self.batch_bar['value'] = value
            self.progress_animation = self.root.after(16, frame)

        frame()

    def feedback(self, message, kind='info'):
        palette = {'info': (C['blue_bg'], C['accent']), 'success': (C['green_bg'], C['success']),
                   'failure': (C['red_bg'], C['danger']), 'warning': (C['amber_bg'], C['amber'])}
        bg, fg = palette[kind]
        self.status.set(message)
        self.footer.configure(bg=bg)
        self.footer_label.configure(bg=bg, fg=fg)

    def callback_error(self, exc, value, tb):
        path = save_error(''.join(traceback.format_exception(exc, value, tb)))
        self.feedback('Erro de interface: {} | {}'.format(value, path), 'failure')
        messagebox.showerror('Falha na interface', '{}\n\nDiagnóstico: {}'.format(value, path),
                             parent=self.root)

    def counts(self):
        states = list(self.states.values())
        total = len(states)
        saved = states.count('success')
        pending = states.count('pending') + states.count('cancelled')
        failed = states.count('failure')
        uncertain = states.count('uncertain')
        self.live_results.set('{} de {} gravados  ·  {} falha(s)  ·  {} a conferir'.format(
            saved, total, failed, uncertain))
        self.update_progress(100.0 * saved / total if total else 0)
        for metric, value in zip(self.metrics, (saved, pending, failed, uncertain)):
            metric.set(str(value))
        waiting = pending + states.count('active') + states.count('review')
        for metric, value in zip(self.batch_metrics, (waiting, saved, failed)):
            metric.set(str(value))
        if total:
            message = '{}% gravado ({} de {})'.format(round(100.0 * saved / total), saved, total)
            if uncertain:
                message += '  ·  {} a conferir'.format(uncertain)
            self.batch_status.set(message)
        else:
            self.batch_status.set('Aguardando planilha')

    def set_row(self, line, state, label, message=None):
        iid = str(line)
        if self.table.exists(iid):
            self.states[line] = state
            self.table.set(iid, 'etapa', label)
            self.table.set(iid, 'motivo', message.splitlines()[0] if message else label)
            tags = (state, 'alternate') if state == 'pending' and line % 2 else (state,)
            self.table.item(iid, tags=tags)
            self.check_table.set(iid, 'confirmado', label)
            self.check_table.item(iid, tags=tags)
            self.row_details[line] = 'Linha {} · {}'.format(line, message or label)
            if iid in self.table.selection():
                self.show_row_detail()
            self.counts()

    def restore_history(self):
        self.report_path = None
        self.open_report.configure(state='disabled' if self.running else 'normal')
        log = batch_log(self.batch)
        if log.is_file():
            self.set_report(log)
        else:
            self.log_path = None
            self.open_log.configure(state='disabled')
        reasons = {}
        history = batch_history(log, self.batch, reasons)
        blocked, pending = False, False
        for line, item in self.batch:
            code = item['codigo_barras']
            status = history.get(code)
            mark = effective_mark(self.batch, history, line, item)
            if mark == CONFIRMED:
                label = {'revertido': 'Revertido', 'revertendo': 'Reversão a conferir'}.get(status, 'Confirmado')
                self.set_row(line, 'success', label, reasons.get(code) if status == 'confirmado' else label)
            elif mark == CHECK_SAVE:
                blocked = True
                if self.states[line] != 'uncertain':
                    self.set_row(line, 'uncertain', 'A conferir', reasons.get(code) or
                                 'Verifique esta entrada no Mobility e use Resolver linha no app.')
            else:
                pending = True
                if status == 'interrompido' and self.states[line] != 'failure':
                    self.set_row(line, 'failure', 'Falha', reasons.get(code))
                elif self.states[line] == 'uncertain':
                    self.set_row(line, 'pending', 'Pendente', reasons.get(code))
        self.start.configure(state='normal' if pending and not history and not blocked else 'disabled')
        reversing = any(status in ('revertendo', 'revertido') for status in history.values())
        self.resume_button.configure(state='normal' if pending and history and not blocked and not reversing
                                     else 'disabled')
        can_revert = not blocked and not self.running and any(
            status in ('confirmado', 'revertendo') for status in history.values())
        self.revert_button.configure(state='normal' if can_revert else 'disabled')
        self.show_row_detail()
        return history

    def create(self):
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.xlsx',initialfile='produtos.xlsx',filetypes=[('Excel','*.xlsx')])
        if path:
            try: template(Path(path), reference=self.reference); self.feedback('Modelo criado: '+Path(path).name,'success')
            except Exception as e: self.feedback(str(e),'failure')

    def load(self, path=None, for_labels=False):
        if self.running or self.labels_tab.printing:
            return
        if path is None:
            path = filedialog.askopenfilename(parent=self.root, initialdir=downloads_directory(),
                                              filetypes=[('Excel', '*.xlsx')])
        if not path:
            return
        path = Path(path)
        try:
            rows = editor_rows(path, preview_only=True)
        except Exception as error:
            self.feedback('Confira os dados da planilha.', 'failure')
            messagebox.showerror('Confira a planilha', str(error), parent=self.root)
            return
        ProductEditor(self, preview=(path, rows),
                      on_import=lambda editor: self.load_batch(path, for_labels, editor))

    def load_batch(self, path, for_labels=False, editor=None):
        try:
            if editor is not None and editor_rows(path, preview_only=True) != editor.preview_rows:
                raise ValueError('A planilha mudou depois de aberta. Reabra o arquivo para ver a prévia atualizada.')
            batch = read_batch(path)
        except Exception as error:
            self.feedback('Confira os dados da planilha.', 'failure')
            messagebox.showerror('Confira a planilha', str(error),
                                 parent=editor.dialog if editor is not None else self.root)
            return
        if editor is not None:
            editor.dialog.destroy()
        self.excel = path
        self.batch = batch
        self.items_by_line = dict(batch)
        self.states = {}
        self.row_details = {}
        self.recent_events[:] = []
        self.record_activity('Planilha validada · {} produtos'.format(len(batch)))
        self.sheet_path.set('{}  ·  {} produtos'.format(path.name, len(batch)))
        self.sheet_continue.pack(side='right')
        self.result_detail.set('')
        for table in (self.check_table, self.table):
            children = table.get_children()
            if children:
                table.delete(*children)
        for line, item in batch:
            tags = ('alternate',) if line % 2 else ()
            self.check_table.insert('', 'end', iid=str(line),
                                    values=(line, 'Pendente') + tuple(item.values()), tags=tags)
            self.table.insert('', 'end', iid=str(line),
                              values=('Pendente', line, item['codigo_barras'], item['descricao'], 'Aguardando cadastro'),
                              tags=tags)
            self.states[line] = 'pending'
        self.counts()
        info = '{}  ·  {} produto(s)'.format(self.excel.name, len(batch))
        if prior_logs(self.excel):
            info += '  ·  Relatório de versão anterior encontrado'
        self.check_info.set(info)
        self.cadastro_page = 'Conferência'
        self.start.configure(state='normal')
        try:
            history = self.restore_history()
        except ValueError as error:
            self.start.configure(state='disabled')
            self.resume_button.configure(state='disabled')
            if not for_labels:
                self.view_results()
            self.feedback(str(error), 'failure')
        else:
            self.show_loaded_batch(history, for_labels)
        if for_labels:
            self.labels_tab.refresh()
            self.labels_tab.products.focus_set()

    def show_loaded_batch(self, history, for_labels):
        if 'uncertain' in self.states.values():
            if not for_labels:
                self.view_results()
            self.feedback('Verifique no Mobility e registre o resultado em Resolver linha antes de retomar.', 'warning')
        elif history or all(state == 'success' for state in self.states.values()):
            if not for_labels:
                self.view_results()
            self.feedback('Histórico do lote carregado.')
        elif for_labels:
            self.feedback('Planilha carregada. Confira a pré-visualização antes de imprimir.', 'success')
        else:
            self.show_page('Conferência', self.start)
            self.feedback('Confira os itens e escolha o modo de cadastro.')

    def choose_profile(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[('Perfil Mobility', '*.json')])
        if not path:
            return
        try:
            with Path(path).open('r', encoding='utf-8-sig') as source:
                config = json.load(source)
            Profile(config)
        except Exception as error:
            self.feedback('Perfil inválido: ' + str(error), 'failure')
            return
        self.profile = config
        self.profile_var.set(Path(path).name + ' · ' +
                             ('novos habilitados' if config.get('permitir_novos') else 'só existentes'))
        self.update_mode()
        self.feedback('Perfil selecionado.', 'success')

    def show_report(self):
        if self.running or not self.batch:
            return
        try:
            if self.report_path is None or not self.report_path.is_file():
                self.report_path = export_batch_report(self.batch, self.reference)
            os.startfile(str(self.report_path), 'open')
        except Exception as error:
            self.feedback('Não foi possível abrir o relatório Excel. {}'.format(error), 'failure')

    def show_log(self):
        if self.log_path is None: return
        try:
            if os.name=='nt': os.startfile(str(self.log_path),'open')
            else: raise RuntimeError('Abra o arquivo: '+str(self.log_path))
        except Exception:
            try:
                with self.log_path.open('r',encoding='utf-8') as f: data=f.read()
                win=tk.Toplevel(self.root); win.title('Relatório Mobility'); win.geometry('780x400'); box=tk.Text(win,wrap='word'); box.pack(fill='both',expand=True); box.insert('1.0',data); box.configure(state='disabled')
            except Exception as e: self.feedback(str(e),'failure')

    def start_revert(self):
        if self.running or not self.batch or self.labels_tab.printing:
            return
        message = ('Restaurar estoque, custo e preço dos produtos cuja ficha ainda corresponde ao fim do lote?\n\n'
                   'Mantenha o Mobility livre. Produtos novos e fichas com divergências ficam para '
                   'conferência manual na aba Dados anteriores do relatório Excel. Depois, você pode '
                   'usar Reverter lote novamente para o app verificar o resultado.')
        if not messagebox.askyesno('Reverter lote', message, icon='warning', default='no', parent=self.root):
            return
        config = self.profile if self.profile is not None else json.loads(PROFILE_EXAMPLE)
        self.running = True
        self.active_line = None
        self.stop_event = Event()
        for tab in ('Etiquetas', 'Configurações'):
            self.tab_controls[tab].state(['disabled'])
        for control in self.mode_buttons:
            control.state(['disabled'])
        for control in (self.open_report, self.revert_button, self.resolve_button, self.resume_button):
            control.configure(state='disabled')
        self.stop.configure(state='normal')
        message = 'Conferindo e restaurando o lote no Mobility.'
        self.current_item.set('Reverter lote')
        self.live_stage.set(message)
        self.feedback(message)

        def work():
            try:
                self.events.put(('rollback', revert_batch(self.batch, config, self.stop_event)))
            except Exception as error:
                self.events.put(('error', str(error)))

        Thread(target=work, daemon=True).start()

    def run(self, resume=False):
        if self.running or not self.batch:
            return
        if self.labels_tab.printing:
            self.feedback('Aguarde o envio das etiquetas antes de iniciar o cadastro.', 'warning')
            return
        automatic = self.mode.get() == 'automatic'
        config = self.profile if self.profile is not None else json.loads(PROFILE_EXAMPLE)
        logs = prior_logs(self.excel)
        try:
            history = batch_history(batch_log(self.batch), self.batch)
        except ValueError as error:
            self.feedback(str(error), 'failure')
            return
        marks = [effective_mark(self.batch, history, line, item) for line, item in self.batch]
        pending = marks.count(PENDING)
        if CHECK_SAVE in marks or (history and pending and not resume):
            self.feedback('Confira o histórico do lote antes de continuar.', 'warning')
            return
        if not pending:
            return
        if config.get('teste_unitario', True) and pending != 1:
            if not messagebox.askyesno('Autorizar lote com vários produtos',
                                       'O perfil selecionado está em teste unitário. Liberar {} produtos '
                                       'pendentes somente nesta execução?'.format(pending),
                                       icon='warning', parent=self.root, default='no'):
                return
            config = dict(config)
            config['teste_unitario'] = False
        if pending and logs:
            message = ('Foram encontrados {} relatório(s) da versão anterior.\n\n'
                       'Confira no Mobility se esta entrada já foi gravada. Repeti-la pode somar '
                       'o estoque novamente. Deseja continuar?').format(len(logs))
            if not messagebox.askyesno('Histórico da versão anterior', message, icon='warning',
                                       parent=self.root, default='no'):
                return
        if pending and automatic:
            message = ('Gravar {} produto(s) de {} sem confirmação por linha?\n\n'
                       'Mantenha o Mobility livre durante o lote. Parar lote interrompe as '
                       'próximas ações. Uma gravação já iniciada pode ser concluída.').format(
                           pending, self.excel.name)
            if not messagebox.askyesno('Autorizar gravação automática', message, icon='warning',
                                       parent=self.root, default='no'):
                return
        for line, item in self.batch:
            if effective_mark(self.batch, history, line, item) == PENDING:
                self.set_row(line, 'pending', 'Pendente')
        self.active_line = None
        self.stop_event = Event()
        self.pause_event = Event()
        self.decision = Queue()
        self.running = True
        self.open_report.configure(state='disabled')
        self.revert_button.configure(state='disabled')
        if automatic:
            self.pause_correction.configure(state='normal')
            self.pause_correction.pack(side='right', padx=(0, SPACE_SM))
        for tab in ('Etiquetas', 'Configurações'):
            self.tab_controls[tab].state(['disabled'])
        self.reviewing = False
        for control in self.mode_buttons:
            control.state(['disabled'])
        self.stop.configure(state='normal')
        self.resume_button.configure(state='disabled')
        self.resolve_button.configure(state='disabled')
        self.current_item.set('Aguardando primeiro produto')
        self.live_stage.set('Conferindo os dados da planilha.')
        self.record_activity('Gravação iniciada · {} pendentes'.format(pending))
        self.show_page('Cadastro', self.stop)
        self.feedback(self.live_stage.get())
        self.show_recording_progress()
        Thread(target=self.work, args=(config, bool(logs), automatic, resume), daemon=True).start()

    def show_recording_progress(self):
        popup = tk.Toplevel(self.root)
        popup.withdraw()
        self.progress_window = popup
        popup.title('Progresso da gravação')
        popup.transient(self.root)
        popup.resizable(False, False)
        popup.protocol('WM_DELETE_WINDOW', self.close_recording_progress)
        popup.bind('<Escape>', lambda event: self.close_recording_progress())
        panel = tk.Frame(popup, bg=C['surface'], padx=SPACE_MD, pady=SPACE_MD)
        panel.pack(fill='both', expand=True)
        self.label(panel, variable=self.current_item, size=12, bold=True, wraplength=320).pack(
            anchor='w')
        self.label(panel, variable=self.live_stage, wraplength=320).pack(anchor='w', pady=(4, 0))
        self.label(panel, variable=self.live_results, color=C['muted'], wraplength=320).pack(
            anchor='w', pady=(SPACE_SM, 0))
        self.recording_stop = self.button(panel, 'Parar lote', self.request_stop, tone='danger')
        self.recording_stop.pack(anchor='e', pady=(SPACE_SM, 0))
        # A janela acompanha o Cadastro sem ficar sobre o Mobility quando ele assume o foco.
        popup.update_idletasks()
        x = self.root.winfo_rootx() + self.root.winfo_width() - popup.winfo_reqwidth() - SPACE_LG
        y = self.root.winfo_rooty() + SPACE_LG
        popup.geometry('+{}+{}'.format(max(0, x), max(0, y)))
        popup.deiconify()
        popup.update_idletasks()

    def close_recording_progress(self):
        if self.progress_window is not None:
            self.progress_window.destroy()
            self.progress_window = None

    def work(self, config, permission, automatic, resume):
        previous = None

        def wait_for_check(title, action, message, recovering=False):
            self.events.put(('review', (title, action, message, recovering)))
            while not self.stop_event.is_set():
                try:
                    return self.decision.get(timeout=0.08)
                except Empty:
                    pass
            return False

        def review(item, result):
            message = review_text(item, result)
            if previous is not None:
                line, prior = previous
                message = 'Produto anterior · linha {} · confirmado\n{} · {}\n\nPróximo produto\n{}'.format(
                    line, prior['codigo_barras'], prior['descricao'] or 'Produto existente', message)
            return wait_for_check('Conferir gravação', 'Autorizar gravação deste produto', message)

        def recover(item, problem, next_product):
            if automatic:
                message = ('{}\n\nNo Mobility, confira a ficha do produto {} e grave a correção. '
                           'Se a entrada já estiver correta e gravada, basta voltar à busca. '
                           'Feche a ficha e qualquer aviso antes de continuar.').format(
                               problem, item['codigo_barras'])
                return wait_for_check('Corrigir no Mobility', 'Reler dados gravados e continuar',
                                      message, recovering=True)
            message = ('Produto a conferir · {} · {} unidade(s)\n{}\n{}\n'
                       'Se a entrada já foi gravada, confira o registro. Caso contrário, conclua a entrada. '
                       'Volte à busca de produtos.').format(
                           item['codigo_barras'], item['quantidade'], item['descricao'], problem)
            action = 'Gravação conferida — continuar'
            if next_product is not None:
                message += '\n\n' + planned_review_text(*next_product)
                action = 'Confirmar a gravação anterior e autorizar o próximo produto'
            return wait_for_check('Conferir e continuar', action, message, recovering=True)

        items = dict(self.batch)

        def notify(kind, line, message):
            nonlocal previous
            if kind == 'line_success':
                previous = (line, items[line])
            self.events.put(('notify', (kind, line, message)))

        try:
            result = run_batch(self.excel, self.batch, config, review,
                               lambda line, stage:self.events.put(('stage', (line, stage))),
                               notify=notify, allow_existing_log=permission, automatic=automatic,
                               stop_event=self.stop_event, resume=resume, confirm_from_program=True,
                               recover=recover, pause_event=self.pause_event)
            self.events.put(('done', result))
        except BatchStopped as error:
            self.events.put(('stopped', str(error)))
        except Exception as error:
            path = save_error(traceback.format_exc())
            self.events.put(('error', '{} | Diagnóstico: {}'.format(error, path)))

    def poll(self):
        try:
            while True:
                try:
                    kind, payload = self.events.get_nowait()
                except Empty:
                    break
                if kind == 'stage':
                    line, stage = payload
                    if not self.stop_event.is_set():
                        self.live_stage.set(stage)
                        if self.active_line == line and self.states[line] == 'active':
                            self.table.set(str(line), 'motivo', stage)
                elif kind == 'notify':
                    self.update_line(*payload)
                elif kind == 'review':
                    if self.stop_event.is_set():
                        continue
                    title, action, message, recovering = payload
                    self.reviewing = True
                    self.pause_correction.configure(state='disabled')
                    self.review_checked.set(False)
                    self.review_title.set('{} · linha {}'.format(title, self.active_line))
                    self.review_approve.configure(text=action)
                    if self.active_line is not None:
                        self.set_row(self.active_line, 'uncertain' if recovering else 'review',
                                     'A conferir' if recovering else 'Em revisão', message)
                    self.review_box.configure(state='normal')
                    self.review_box.delete('1.0', 'end')
                    self.review_box.insert('1.0', message)
                    self.review_box.configure(state='disabled')
                    self.layout_review(self.page_shell.winfo_height())
                    self.root.lift()
                    if self.current_page == 'Cadastro':
                        self.review_approve.focus_set()
                    self.feedback('Confira os dados e marque a caixa na aba Cadastro.', 'warning')
                elif kind in ('error', 'done', 'stopped', 'rollback'):
                    self.finish(kind, payload)
        finally:
            self.poll_job = self.root.after(80, self.poll)

    def set_report(self, path):
        self.log_path = path
        self.open_log.configure(state='normal')

    def update_line(self, event, line, message):
        if event == 'report':
            self.set_report(Path(message))
            return
        if event == 'line_start':
            self.active_line = line
            item = self.items_by_line[line]
            name = item['descricao'] or item['codigo_barras']
            self.current_item.set('Linha {}  ·  {}'.format(line, name))
            self.set_row(line, 'active', 'Em andamento')
            if not self.stop_event.is_set() and not self.pause_event.is_set():
                self.pause_correction.configure(state='normal')
            return
        state, label, severity = {
            'line_success': ('success', 'Confirmado', 'success'),
            'line_failure': ('failure', 'Falha', 'failure'),
            'line_uncertain': ('uncertain', 'Gravação a conferir', 'warning'),
            'line_review_stop': ('cancelled', 'Interrompido', 'warning'),
        }[event]
        self.set_row(line, state, label, message)
        self.record_activity('Linha {} · {}'.format(line, label))
        self.active_line = None
        self.feedback('Linha {} · {}'.format(line, message.splitlines()[0]), severity)

    def finish(self, kind, payload):
        self.close_recording_progress()
        self.running = False
        self.pause_correction.pack_forget()
        for tab in ('Etiquetas', 'Configurações'):
            self.tab_controls[tab].state(['!disabled'])
        self.reviewing = False
        self.layout_review(self.page_shell.winfo_height())
        self.stop.configure(state='disabled')
        for control in self.mode_buttons:
            control.state(['!disabled'])
        if kind == 'error':
            if self.active_line is not None:
                self.set_row(self.active_line, 'failure', 'Falha', payload)
            self.active_line = None
            self.feedback(payload, 'failure')
        elif kind == 'stopped':
            self.feedback(payload, 'warning')
        elif kind == 'rollback':
            count, pending = payload
            summary = '{} produto(s) com reversão verificada.'.format(count)
            self.feedback(summary, 'warning' if pending else 'success')
            if pending:
                messagebox.showwarning('Reversão do lote', summary + '\n\n' + '\n'.join(pending),
                                       parent=self.root)
        else:
            count, log, completed = payload
            if log.is_file():
                self.set_report(log)
            if completed:
                pending = len(self.batch) - count
                summary = 'Lote concluído. {} produto(s) confirmado(s).'.format(count)
                if pending:
                    summary += ' {} produto(s) para revisar no relatório.'.format(pending)
                self.feedback(summary, 'warning' if pending else 'success')
            elif self.status.get() == STOPPING:
                self.feedback('Lote interrompido. Confira o estado do Mobility.', 'warning')
        try:
            self.restore_history()
        except (ValueError, OSError) as error:
            self.start.configure(state='disabled')
            self.resume_button.configure(state='disabled')
            self.feedback(str(error), 'failure')
        else:
            try:
                self.report_path = export_batch_report(self.batch, self.reference)
            except Exception as error:
                self.feedback('Relatório Excel pendente. {}'.format(error), 'warning')
        self.cadastro_page = 'Conferência'
        self.view_results()

    def request_correction(self):
        if not self.running or self.reviewing or self.stop_event.is_set() or self.pause_event.is_set():
            return
        self.pause_event.set()
        self.pause_correction.configure(state='disabled')
        self.feedback('Pausa solicitada para o próximo produto que ainda não começou a gravar.', 'warning')

    def request_stop(self):
        if not self.running or self.stop_event.is_set():
            return
        self.stop_event.set()
        self.pause_correction.configure(state='disabled')
        if self.reviewing:
            self.reviewing = False
            self.layout_review(self.page_shell.winfo_height())
        self.stop.configure(state='disabled')
        self.live_stage.set(STOPPING)
        if self.progress_window is not None:
            self.recording_stop.configure(state='disabled')
        self.feedback(STOPPING, 'warning')

    def answer(self):
        if self.reviewing and self.review_checked.get():
            self.reviewing = False
            self.layout_review(self.page_shell.winfo_height())
            self.live_stage.set('Confirmação recebida. Verificando o Mobility.')
            self.stop.focus_set()
            self.decision.put(True)

    def close(self):
        if self.labels_tab.printing:
            self.feedback('Aguarde o envio das etiquetas antes de fechar.', 'warning')
            return
        if self.running:
            self.request_stop()
            return
        self.root.after_cancel(self.poll_job)
        if self.progress_animation is not None:
            self.root.after_cancel(self.progress_animation)
        if self.nav_animation is not None:
            self.root.after_cancel(self.nav_animation)
        self.root.destroy()


if __name__ == '__main__':
    try:
        if len(sys.argv)>1: cli()
        else:
            configure_ui_dpi()
            private_fonts = load_private_fonts(Path(__file__).resolve().parent)
            window = tk.Tk()
            CadastroWindow(window, private_fonts)
            window.mainloop()
    except Exception as error:
        path=save_error(traceback.format_exc())
        print('Falha: {}\nDiagnostico: {}'.format(error,path),file=sys.stderr)
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,'{}\n\nDiagnostico: {}'.format(error,path),'SilviaStore - Erro de inicializacao',16)
        except Exception: pass
        sys.exit(1)
