"""SilviaStore - Cadastro no Mobility, adaptado para Python 3.4.4 (32 bits).
Dependencias: openpyxl 2.5.14, jdcal 1.4.1, et_xmlfile 1.0.1,
pywinauto 0.6.8, six 1.12.0, comtypes 1.1.7 e pywin32 221 (32 bits).
Execute com C:\\Python34\\python.exe cadastro_mobility_v4_1.py
Modo manual por padrão. O modo automático requer autorização para o lote.
Calibre o perfil local antes de iniciar. Teste em ambiente seguro.
"""

import argparse
import json
import os
import re
import sys
import traceback
import tempfile
import time
import uuid
from decimal import Decimal
from pathlib import Path
from collections import OrderedDict
from threading import Event, Thread

try:
    from openpyxl import Workbook, load_workbook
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
    ('grupo', ('Grupo (novo)', 23)),
    ('compra', ('Custo com impostos *', 24)),
    ('venda', ('Preço de venda *', 22)),
    ('ncm', ('NCM (novo)', 16)),
])
HEADERS = tuple(label for label, width in FIELDS.values())


def template(path):
    if EXCEL_ERROR is not None:
        raise RuntimeError('Dependencia Excel indisponivel: ' + EXCEL_ERROR)
    book = Workbook()
    sheet = book.active
    sheet.title = 'Produtos'
    sheet.append(HEADERS)
    sheet.freeze_panes = 'A2'
    for index, (field, (_, width)) in enumerate(FIELDS.items(), 1):
        column = sheet.column_dimensions[get_column_letter(index)]
        column.width = width
        column.number_format = {'compra': '0.00', 'venda': '0.00', 'quantidade': '0'}.get(field, '@')
        for row in range(2, 102):
            cell = sheet.cell(row, index)
            cell.number_format = column.number_format
    table = Table(displayName='CadastroProdutos', ref='A1:{}101'.format(get_column_letter(len(FIELDS))))
    table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    sheet.add_table(table)
    with path.open('xb') as output:
        book.save(output)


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
            raise ValueError('{}: cole como texto'.format(field))
        item[field] = ' '.join((value or '').split()).upper()
    if len(item['descricao']) > 60:
        raise ValueError('descrição: limite de 60 caracteres')
    if not re.fullmatch(r'[0-9]{1,14}', item['codigo_barras']):
        raise ValueError('código de barras: informe de 1 a 14 dígitos em texto')
    if item['ncm'] and not re.fullmatch(r'[0-9]{8}', item['ncm']):
        raise ValueError('NCM: informe oito dígitos em texto')
    quantity = item['quantidade']
    if not re.fullmatch(r'[0-9]{1,9}', str(quantity).strip()) or int(quantity) < 1:
        raise ValueError('quantidade comprada: informe um inteiro positivo')
    item['quantidade'] = str(int(quantity))
    for field in ('compra', 'venda'):
        item[field] = price(item[field], field)
    return item


def read_batch(path):
    if EXCEL_ERROR is not None:
        raise RuntimeError('Dependencia Excel indisponivel: ' + EXCEL_ERROR)
    book = load_workbook(str(path), read_only=True, keep_links=False)
    try:
        if 'Produtos' not in book.sheetnames:
            raise ValueError('Use a aba Produtos do modelo.')
        rows = book['Produtos'].iter_rows(min_col=1, max_col=len(FIELDS))
        if tuple(cell.value for cell in next(rows, ())) != HEADERS:
            raise ValueError('Os cabeçalhos devem corresponder ao modelo, na mesma ordem.')
        batch, errors, seen = [], [], {}
        for line, cells in enumerate(rows, 2):
            values = [cell.value for cell in cells]
            if all(value is None or isinstance(value, str) and not value.strip() for value in values):
                continue
            try:
                if any(cell.data_type in ('f', 'e') for cell in cells):
                    raise ValueError('substitua fórmulas e erros por valores')
                item = product(values)
                code = item['codigo_barras']
                if code in seen:
                    raise ValueError('código de barras repetido na linha {}'.format(seen[code]))
                seen[code] = line
                batch.append((line, item))
            except ValueError as error:
                errors.append('Linha {}: {}'.format(line, error))
        if errors:
            raise ValueError('\n'.join(errors))
        if not batch:
            raise ValueError('Nenhum produto preenchido.')
        return batch
    finally:
        book.close()


def preview(batch):
    labels = ('Linha', 'Código de barras', 'Descrição (novo)', 'Qtd.', 'Grupo (novo)', 'Custo c/ impostos', 'Venda', 'NCM (novo)')
    rows = [labels] + [(str(line),) + tuple(item.values()) for line, item in batch]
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
             'Estoque a gravar: {}'.format(result['estoque_enviado']),
             'Preço de custo com impostos: R$ {}'.format(item['compra']),
             'Preço de venda: R$ {}'.format(item['venda'])]
    if result['tipo'] == 'novo':
        lines.extend(('Grupo: {}'.format(item['grupo']), 'NCM: {}'.format(item['ncm'])))
    else:
        lines.insert(2, 'Estoque anterior: {}'.format(result['estoque_anterior']))
    return '\n'.join(lines)


def review_instructions():
    return ('Confira os valores no Mobility. Para gravar, clique em Confirmar no ERP, '
            'verifique a gravação e dispense a mensagem, se houver. Para desistir, '
            'use Parar lote e confira a edição aberta no Mobility.')


def prior_logs(excel):
    base = excel.with_suffix('.mobility.jsonl')
    logs = [base] if base.is_file() else []
    logs.extend(sorted(excel.parent.glob(excel.stem + '.mobility.*.jsonl')))
    return logs


def unique_log_path(excel):
    stamp = time.strftime('%Y%m%d-%H%M%S')
    return excel.with_name('{}.mobility.{}-{}.jsonl'.format(excel.stem, stamp, uuid.uuid4().hex[:8]))


class BatchStopped(Exception):
    pass


class ConfirmationPending(Exception):
    pass


def run_batch(excel, batch, profile_path, review, report, notify=None,
              allow_existing_log=False, automatic=False, stop_event=None):
    def check_stop():
        if stop_event is not None and stop_event.is_set():
            raise BatchStopped('Parada solicitada. Confira a edição atual no Mobility.')

    check_stop()
    log = excel.with_suffix('.mobility.jsonl')
    if prior_logs(excel):
        if not allow_existing_log:
            raise ValueError('Confira os relatórios anteriores antes de repetir o lote.')
        log = unique_log_path(excel)
    if isinstance(profile_path, dict):
        profile = Profile(profile_path)
    else:
        with profile_path.open('r', encoding='utf-8-sig') as source:
            profile = Profile(json.load(source))
    if profile.pilot and len(batch) != 1:
        raise ValueError('Primeiro teste: use um Excel com exatamente um produto.')
    profile.check_stop = check_stop
    app = connect(profile.executable)
    check_stop()
    profile.check_start(app)
    confirmed = 0
    with log.open('x', encoding='utf-8') as journal:
        if notify is not None:
            notify('report', None, str(log))
        for line, item in batch:
            if stop_event is not None and stop_event.is_set():
                return confirmed, log, False

            def stage(message):
                report(line, message)

            def before_confirm():
                record(journal, line, item, 'confirmacao_automatica_iniciada')

            record(journal, line, item, 'em_andamento')
            if notify is not None:
                notify('line_start', line, 'Linha iniciada')
            confirmation_pending = False
            try:
                form, result = profile.prepare(app, item, stage)
                if automatic:
                    stage('Gravando e conferindo no Mobility')
                    check_stop()
                    profile.confirm(app, form, item['codigo_barras'], before_confirm)
                    confirmation_pending = True
                    profile.verify_saved(app, item, result)
                    result['verificacao'] = 'releitura'
                else:
                    stage('Aguardando revisão manual no Mobility')
                    check_stop()
                    if not review(item, result):
                        raise BatchStopped('Revisão interrompida. Confira a edição no Mobility.')
                    confirmation_pending = True
                    profile.check_start(app)
            except (BatchStopped, ConfirmationPending) as error:
                if confirmation_pending or isinstance(error, ConfirmationPending):
                    status, event = 'gravacao_a_conferir', 'line_uncertain'
                    message = 'Gravação a conferir antes de repetir. {}'.format(error)
                else:
                    status, event = 'interrompido_pelo_operador', 'line_review_stop'
                    message = str(error)
                record(journal, line, item, status, motivo=str(error))
                if notify is not None:
                    notify(event, line, message)
                else:
                    stage(message)
                return confirmed, log, False
            except Exception as error:
                status = 'gravacao_a_conferir' if confirmation_pending else 'interrompido'
                record(journal, line, item, status, motivo=str(error))
                save_error(traceback.format_exc())
                message = ('Confira a gravação no Mobility antes de repetir. ' if confirmation_pending else '') + str(error)
                if notify is not None:
                    notify('line_uncertain' if confirmation_pending else 'line_failure', line, message)
                else:
                    stage('Falha: ' + message)
                return confirmed, log, False
            record(journal, line, item, 'confirmado', **result)
            confirmed += 1
            message = 'Conferido no Mobility' if automatic else 'Confirmado pelo operador'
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
                                          lambda line, message: print('Linha {}: {}'.format(line, message), flush=True))
        print('{} produto(s) confirmado(s). Relatório: {}'.format(count, log.resolve()))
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

    def check_start(self, app):
        if self.dialogs(app):
            raise ValueError('Resolva a janela pendente e volte a busca de produtos.')
        listing = self.window(app, 'lista')
        listing.wait('ready', timeout=5)
        self.field(listing, 'busca')
        if self.dialogs(app) or not listing.is_enabled():
            raise ValueError('A busca de produtos está bloqueada por uma janela do Mobility.')
        return listing

    @staticmethod
    def relative_rect(control, root):
        r = control.rectangle()
        return [r.left-root.left, r.top-root.top, r.right-root.left, r.bottom-root.top]

    def locate_control(self, window, label, criteria, expected, ready=True, timeout=12):
        # Delphi may use transient HWND-derived control IDs. Do not use an ID
        # alone: require a unique visible match of class and calibrated geometry.
        deadline = time.monotonic() + timeout
        last = 'nenhum controle da classe esperada'
        while True:
            self.check_stop()
            try:
                parent = window.wrapper_object()
                root = parent.rectangle()
                if abs(root.width()-771)>4 or abs(root.height()-558)>4:
                    raise ValueError('Janela Produtos com tamanho diferente do calibrado (771 x 558). Restaure a janela sem maximizar.')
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
        if name in ('estoque', 'compra', 'venda'):
            return number(observed) == number(value)
        if name == 'grupo':
            return (re.fullmatch(r'[0-9]+', observed) is not None
                    and int(observed) == int(value))
        return observed == value

    def verify(self, window, name, value):
        observed = self.field(window, name, ready=False).window_text().strip()
        if not self.matches(name, observed, value):
            if name == 'grupo':
                raise ValueError('Grupo recusado pelo Mobility. Código enviado: {!r}. '
                                 'Código lido: {!r}. Confira o código cadastrado no ERP '
                                 'e não confirme a edição.'.format(value, observed))
            raise ValueError('Valor divergente no campo {}. Nao confirme.'.format(name))
        return observed

    def write(self, window, name, value):
        from pywinauto.keyboard import send_keys
        c = self.focus(window, name)
        # Escape metacharacters in the keyboard grammar; no Enter is sent here.
        literal = ''.join('{' + ch + '}' if ch in '+^%~(){}' else ch for ch in value)
        self.check_stop()
        # The group edit can ignore Ctrl+A in Delphi.
        send_keys('{HOME}+{END}' if name == 'grupo' else '^a', pause=0.05)
        if not c.has_keyboard_focus():
            raise ValueError('Foco perdido em {}.'.format(name))
        self.check_stop()
        send_keys(literal, with_spaces=True, pause=0.02, vk_packet=name != 'grupo')
        return self.verify(window, name, value)

    def tab(self, form, name):
        from pywinauto import mouse
        self.check_stop()
        tab = form.child_window(class_name='TAdvTabSheet', title_re='(?i)^ca&?dastro$' if name=='cadastro' else '(?i)^cus&?tos$')
        if tab.exists(timeout=0) and tab.is_visible():
            return
        panel = self.locate_control(form, 'painel de abas', {'class_name':'TAdvPageControl'}, [3,154,768,540])
        r = panel.rectangle()
        self.check_stop()
        form.wrapper_object().set_focus()
        # Header points derived from the observed layout, checked against the visible tab after click.
        import ctypes
        from ctypes import wintypes
        x, y = r.left+(50 if name=='cadastro' else 165), r.top+14
        user = ctypes.windll.user32
        user.WindowFromPoint.argtypes = [wintypes.POINT]
        user.WindowFromPoint.restype = wintypes.HWND
        user.IsChild.argtypes = [wintypes.HWND,wintypes.HWND]
        user.IsChild.restype = wintypes.BOOL
        hit = user.WindowFromPoint(wintypes.POINT(x,y))
        if not hit or (hit != panel.handle and not user.IsChild(panel.handle, hit)):
            raise ValueError('A aba esta coberta por outra janela. Nao foi efetuado clique.')
        self.check_stop()
        mouse.click(coords=(x,y))
        tab.wait('visible', timeout=4)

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
        if not self.field(listing, 'busca').has_keyboard_focus() or self.dialogs(app):
            raise ValueError('Foco perdido ou diálogo aberto antes da pesquisa.')
        self.check_stop()
        send_keys('{ENTER}', pause=0.12)
        return self.lookup_result(app, code)

    def prepare(self, app, item, stage):
        stage('Buscando código de barras')
        dialog = self.search(app, item['codigo_barras'])
        is_new = dialog is not None
        if is_new:
            if not self.allow_new:
                raise ValueError('Produto inexistente. Neste primeiro teste, clique Nao no Mobility e use um produto existente.')
            missing = [k for k in ('descricao','grupo','ncm') if not item[k]]
            if missing:
                raise ValueError('Produto novo. Complete: '+', '.join(missing))
            if not re.fullmatch(r'[0-9]+', item['grupo']):
                raise ValueError('Grupo (novo): informe o código numérico do grupo no Mobility '
                                 'na coluna D. O nome do grupo não identifica o campo Código.')
            candidates = [c for c in dialog.descendants() if c.class_name()=='Button' and c.control_id()==6 and c.window_text()=='&Sim' and c.is_visible() and c.is_enabled()]
            if len(candidates)!=1:
                raise ValueError('Botao Sim nao identificado com seguranca.')
            self.check_stop()
            candidates[0].click()
        form = self.window(app,'formulario')
        form.wait('ready',timeout=5)
        self.tab(form,'cadastro')
        self.verify(form,'codigo_atual',item['codigo_barras'])
        description = self.write(form,'descricao',item['descricao']) if is_new else self.field(form,'descricao',False).window_text().strip()
        if not description:
            raise ValueError('Descricao vazia. Confira o produto.')
        if is_new:
            self.focus(form,'descricao_resumida')
        current = self.field(form,'estoque',False).window_text().strip()
        if not is_new and number(current)<0:
            raise ValueError('Estoque negativo: revise manualmente antes de somar a compra.')
        stock = item['quantidade'] if is_new else stock_after_receipt(current,item['quantidade'])
        stage('Preenchendo estoque e custos')
        self.write(form,'estoque',stock)
        if is_new:
            stage('Validando código do grupo')
            self.write(form, 'grupo', item['grupo'])
            try:
                self.focus(form, 'descricao_resumida')
            except Exception:
                if self.dialogs(app):
                    raise ValueError('O Mobility abriu um diálogo ao validar o grupo. '
                                     'Confira o código do grupo e não confirme.')
                raise
            self.verify(form, 'grupo', item['grupo'])
        self.tab(form,'custos')
        if self.dialogs(app):
            raise ValueError('Dialogo inesperado ao abrir Custos. Nao confirme.')
        self.write(form,'compra',item['compra'])
        self.write(form,'venda',item['venda'])
        if is_new:
            self.write(form,'ncm',item['ncm'])
        # Leave the last edited control, without Enter or Confirmar.
        self.focus(form,'compra')
        self.verify(form,'compra',item['compra'])
        self.verify(form,'venda',item['venda'])
        if is_new:
            self.verify(form,'ncm',item['ncm'])
        self.tab(form,'cadastro')
        self.verify(form,'codigo_atual',item['codigo_barras'])
        self.verify(form,'estoque',stock)
        if is_new:
            self.verify(form,'descricao',item['descricao'])
            self.verify(form,'grupo',item['grupo'])
        self.tab(form,'custos')
        self.verify(form,'compra',item['compra'])
        self.verify(form,'venda',item['venda'])
        if self.dialogs(app):
            raise ValueError('Dialogo inesperado antes da revisao. Nao confirme.')
        result = {'tipo':'novo' if is_new else 'existente','descricao_etiqueta':description,
                  'estoque_anterior':None if is_new else current,'estoque_enviado':stock,'verificacao':'operador'}
        return form, result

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
        rect = control.client_rect()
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
            self.verify(form, 'codigo_atual', code)
            self.check_stop()
            control.click(coords=(rect.width() // 2, rect.height() // 2))
            self.check_start(app)
        except Exception as error:
            if before_click is not None:
                raise ConfirmationPending(str(error)) from error
            raise

    def confirm(self, app, form, code, before_confirm):
        self.tab(form, 'cadastro')
        self.verify(form, 'codigo_atual', code)
        self.click_form_button(app, form, 'Confirmar', code, before_confirm)

    def verify_saved(self, app, item, result):
        if self.search(app, item['codigo_barras']) is not None:
            raise ValueError('Produto não encontrado na conferência após a gravação.')
        form = self.window(app, 'formulario')
        form.wait('ready', timeout=5)
        self.tab(form, 'cadastro')
        self.verify(form, 'codigo_atual', item['codigo_barras'])
        self.verify(form, 'estoque', result['estoque_enviado'])
        is_new = result['tipo'] == 'novo'
        if is_new:
            self.verify(form, 'descricao', item['descricao'])
            self.verify(form, 'grupo', item['grupo'])
        self.tab(form, 'custos')
        self.verify(form, 'compra', item['compra'])
        self.verify(form, 'venda', item['venda'])
        if is_new:
            self.verify(form, 'ncm', item['ncm'])
        self.tab(form, 'cadastro')
        self.click_form_button(app, form, 'Cancelar', item['codigo_barras'])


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
  "teste_unitario": true,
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



# Colors from SilviaStore styles/system.css (light theme).
C = {'bg':'#f4f5fa','nav':'#fbfcff','surface':'#ffffff','raised':'#eef1f8',
     'border':'#dce0ec','strong':'#a0aac3','text':'#191f35','muted':'#505a73',
     'accent':'#364bb2','accent_hover':'#283c9b','accent_ink':'#ffffff',
     'hover':'#e4e8f4','selected':'#e5eaff','selected_ink':'#253979',
     'mark':'#39458d','mark_ink':'#e4e9ff','metric_border':'#bbc7ef',
     'success':'#176b50','danger':'#a32640','amber':'#765113','violet':'#583889',
     'blue_bg':'#e4e9ff','green_bg':'#dcf4e9','red_bg':'#fce5e9',
     'amber_bg':'#fff0d9','violet_bg':'#f0e7fd'}
SPACE_SM, SPACE_MD, SPACE_LG = 8, 12, 16
RADIUS_CONTROL, RADIUS_PANEL = 14, 18
MOTION_FAST = 0.180
STOPPING = 'Parada solicitada. Aguardando a etapa atual.'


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


class CadastroWindow:
    def __init__(self, root):
        self.root = root
        root.title('SilviaStore | Cadastro de produtos 4.2')
        root.configure(bg=C['bg'])
        width = min(1240, root.winfo_screenwidth()-50)
        height = min(680, root.winfo_screenheight()-100)
        root.geometry('{}x{}'.format(width,height))
        root.minsize(950, 550)
        self.events = Queue(); self.decision = Queue()
        self.running = False; self.reviewing = False
        self.stop_event = Event()
        self.mode = tk.StringVar(root, 'manual')
        self.progress_animation = None
        self.progress_target = 0
        installed = {family.lower(): family for family in font.families(root)}
        native_font = installed.get('segoe ui') or font.nametofont('TkDefaultFont', root=root).actual('family')
        self.body_font = installed.get('inter', native_font)
        self.heading_font = installed.get('inter tight', self.body_font)
        self.excel = None; self.batch = []; self.states = {}; self.active_line = None
        self.profile = None; self.log_path = None
        self.buttons = []
        self.status = tk.StringVar(root, 'Abra um Excel para começar.')
        self.file_var = tk.StringVar(root, 'Nenhuma planilha')
        self.profile_var = tk.StringVar(root, 'Integrado · novos habilitados')
        self.report_var = tk.StringVar(root, 'Nenhum relatório')
        self.progress = tk.StringVar(root, '0 de 0 finalizados')
        self.values = {key:tk.StringVar(root, '0') for key in ('total','pending','success','failure','active','cancelled')}
        self.setup_style()
        self.root.report_callback_exception = self.callback_error

        top = tk.Frame(root, bg=C['nav'], highlightbackground=C['border'], highlightcolor=C['border'], highlightthickness=1)
        top.pack(fill='x')
        self.brand_mark = control_image(root, C['mark'], C['mark'], C['nav'], radius=13, size=40)
        tk.Label(top,text='S',image=self.brand_mark,compound='center',font=(self.heading_font,16,'bold'),
                 bg=C['nav'],fg=C['mark_ink'],bd=0).pack(side='left',padx=(SPACE_LG,SPACE_MD),pady=SPACE_SM)
        brand = tk.Frame(top,bg=C['nav']); brand.pack(side='left',pady=8)
        self.label(brand,'SilviaStore',16,True,bg=C['nav']).pack(anchor='w')
        self.label(brand,'Produtos  /  Importação Mobility',9,color=C['muted'],bg=C['nav']).pack(anchor='w')
        self.stop = self.button(top, 'Parar lote', self.request_stop, tone='danger', background=C['nav'])
        self.stop.pack(side='right', padx=SPACE_LG)
        self.stop.configure(state='disabled')

        body = tk.Frame(root,bg=C['bg']); body.pack(fill='both',expand=True,padx=16,pady=12)
        body.grid_columnconfigure(0,weight=1); body.grid_rowconfigure(0,weight=1)
        main = tk.Frame(body,bg=C['bg']); main.grid(row=0,column=0,sticky='nsew',padx=(0,12))
        heading = tk.Frame(main,bg=C['bg']); heading.pack(fill='x')
        self.label(heading,'Cadastro de produtos',21,True,bg=C['bg']).pack(anchor='w')
        self.mode_hint = tk.StringVar(root)
        modes = tk.Frame(main, bg=C['bg'])
        modes.pack(fill='x', pady=(SPACE_SM, SPACE_SM))
        self.mode_controls = []
        for value, title in (('manual', 'Com confirmação'), ('automatic', 'Sem confirmação')):
            choice = ttk.Radiobutton(modes, text=title, value=value, variable=self.mode,
                                     command=self.update_mode, style='Segment.Mobility.TRadiobutton')
            choice.pack(side='left', padx=(0, SPACE_SM))
            self.mode_controls.append(choice)
        hint = self.label(main, variable=self.mode_hint, size=9, color=C['muted'], bg=C['bg'])
        hint.pack(fill='x', pady=(0, SPACE_MD))
        hint.bind('<Configure>', lambda e: hint.configure(wraplength=e.width))
        actions = tk.Frame(main,bg=C['bg']); actions.pack(fill='x',pady=(0,10))
        for label, fn in [('Criar modelo',self.create),('Abrir Excel',self.load),('Selecionar perfil',self.choose_profile)]:
            btn=self.button(actions,label,fn,background=C['bg']); btn.pack(side='left',padx=(0,6)); self.buttons.append(btn)
        self.start=self.button(actions,'Preparar cadastro',self.run,True,background=C['bg']); self.start.pack(side='right'); self.start.configure(state='disabled')
        self.update_mode()
        table_card=self.card(main); table_card.pack(fill='both',expand=True)
        self.table_card = table_card
        title_row=tk.Frame(table_card,bg=C['surface']); title_row.pack(fill='x',padx=12,pady=8)
        self.label(title_row,'Itens do lote',12,True).pack(side='left')
        self.label(title_row,variable=self.file_var,size=9,color=C['muted']).pack(side='right')
        tablebox=tk.Frame(table_card,bg=C['surface']); tablebox.pack(fill='both',expand=True,padx=10,pady=(0,10))
        tablebox.grid_rowconfigure(0,weight=1); tablebox.grid_columnconfigure(0,weight=1)
        columns=('etapa','linha')+tuple(FIELDS)
        self.table=ttk.Treeview(tablebox,columns=columns,show='headings',selectmode='browse',style='Mobility.Treeview',height=5)
        labels=[('etapa','Status',172),('linha','Linha',48)]+[(key,label.replace(' *',''),max(88,min(210,w*6))) for key,(label,w) in FIELDS.items()]
        for key,label,col_width in labels:
            self.table.heading(key,text=label); self.table.column(key,width=col_width,minwidth=40,stretch=False,anchor='w')
        for tag,bg,fg in [('pending',C['surface'],C['muted']),('active',C['blue_bg'],C['accent']),('review',C['amber_bg'],C['amber']),('success',C['green_bg'],C['success']),('failure',C['red_bg'],C['danger']),('cancelled',C['raised'],C['muted'])]:
            self.table.tag_configure(tag,background=bg,foreground=fg)
        sy=ttk.Scrollbar(tablebox,orient='vertical',command=self.table.yview)
        sx=ttk.Scrollbar(tablebox,orient='horizontal',command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.table.grid(row=0,column=0,sticky='nsew'); sy.grid(row=0,column=1,sticky='ns'); sx.grid(row=1,column=0,sticky='ew')

        self.review_panel=Panel(main,C['amber_bg'],C['border'],C['bg'])
        self.label(self.review_panel,'Aguardando sua revisão',12,True,C['amber'],C['amber_bg']).pack(anchor='w',padx=12,pady=(8,2))
        review_content = tk.Frame(self.review_panel, bg=C['amber_bg'])
        review_content.pack(fill='x', padx=SPACE_MD)
        self.review_box=tk.Text(review_content,height=5,wrap='word',font=(self.body_font,10),bg=C['amber_bg'],fg=C['text'],relief='flat',padx=0,pady=3,state='disabled')
        review_scroll = ttk.Scrollbar(review_content, command=self.review_box.yview)
        self.review_box.configure(yscrollcommand=review_scroll.set)
        review_scroll.pack(side='right', fill='y')
        self.review_box.pack(side='left', fill='x', expand=True)
        ra=tk.Frame(self.review_panel,bg=C['amber_bg']); ra.pack(fill='x',padx=12,pady=8)
        self.button(ra,'Parar e revisar no ERP',self.request_stop,
                    background=C['amber_bg']).pack(side='left')
        self.review_approve = self.button(ra,'Já confirmei no Mobility',
                                          self.answer,True,background=C['amber_bg'])
        self.review_approve.pack(side='right')

        side=tk.Frame(body,bg=C['bg'],width=294); side.grid(row=0,column=1,sticky='nsew'); side.pack_propagate(False)
        summary=self.card(side); summary.pack(fill='x',pady=(0,8))
        self.label(summary,'Visão geral do lote',12,True).pack(anchor='w',padx=10,pady=(9,6))
        tiles=tk.Frame(summary,bg=C['surface']); tiles.pack(fill='x',padx=8,pady=(0,8))
        for i,(key,title,bg,fg) in enumerate([('total','Total',C['blue_bg'],C['accent']),('pending','Pendentes',C['raised'],C['muted']),('success','Sucessos',C['green_bg'],C['success']),('failure','Falhas',C['red_bg'],C['danger']),('active','Em curso',C['amber_bg'],C['amber']),('cancelled','Cancelados',C['violet_bg'],C['violet'])]):
            tile=tk.Frame(tiles,bg=bg); tile.grid(row=i//3,column=i%3,sticky='ew',padx=3,pady=3)
            self.label(tile,title,9,True,fg,bg).pack(anchor='w',padx=5,pady=(3,0))
            self.label(tile,variable=self.values[key],size=17,bold=True,color=fg,bg=bg).pack(anchor='w',padx=5,pady=(0,3))
        tiles.columnconfigure(0,weight=1); tiles.columnconfigure(1,weight=1); tiles.columnconfigure(2,weight=1)
        self.label(summary,variable=self.progress,size=9,color=C['muted']).pack(anchor='w',padx=12)
        self.bar=ttk.Progressbar(summary,style='Mobility.Horizontal.TProgressbar',maximum=100,mode='determinate')
        self.bar.pack(fill='x',padx=12,pady=(4,12))
        details=self.card(side); details.pack(fill='x',pady=(0,8))
        self.label(details,'Conexão e arquivos',11,True).pack(anchor='w',padx=10,pady=(8,4))
        for title,var in [('Perfil',self.profile_var),('Relatório',self.report_var)]:
            self.label(details,title,9,True,color=C['muted']).pack(anchor='w',padx=10)
            self.label(details,variable=var,size=9,wraplength=260).pack(anchor='w',padx=10,pady=(1,5))
        self.open_report=self.button(details,'Abrir relatório',self.show_report); self.open_report.pack(anchor='w',padx=10,pady=(0,8)); self.open_report.configure(state='disabled')
        history=self.card(side); history.pack(fill='both',expand=True)
        self.label(history,'Atividade recente',11,True).pack(anchor='w',padx=10,pady=(8,4))
        hframe=tk.Frame(history,bg=C['surface']); hframe.pack(fill='both',expand=True,padx=9,pady=(0,8))
        self.history=tk.Text(hframe,height=3,wrap='word',bg=C['surface'],fg=C['muted'],font=(self.body_font,9),relief='flat',state='disabled')
        hs=ttk.Scrollbar(hframe,command=self.history.yview); self.history.configure(yscrollcommand=hs.set)
        hs.pack(side='right',fill='y'); self.history.pack(side='left',fill='both',expand=True)
        for kind,fg in [('info',C['muted']),('success',C['success']),('failure',C['danger']),('warning',C['amber'])]: self.history.tag_configure(kind,foreground=fg)
        self.footer=tk.Frame(root,bg=C['blue_bg']); self.footer.pack(fill='x',side='bottom',before=body)
        self.footer_label=self.label(self.footer,variable=self.status,size=10,color=C['accent'],bg=C['blue_bg'],wraplength=width-48,padx=16,pady=8)
        self.footer_label.pack(fill='x')
        self.footer_label.bind('<Configure>', lambda e: self.footer_label.configure(wraplength=max(100,e.width-32)))
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind('<Escape>', lambda event:self.request_stop())
        root.after(80,self.poll)
        self.log_event('Aplicativo iniciado.')
        if EXCEL_ERROR is not None:
            self.feedback('Dependência Excel indisponível: '+EXCEL_ERROR,'failure')

    def update_mode(self):
        automatic = self.mode.get() == 'automatic'
        if automatic:
            message = 'Grava e confere todo o lote automaticamente. Use Parar lote para interromper.'
            if self.profile is not None and self.profile.get('teste_unitario', True):
                message = 'Grava automaticamente. O perfil selecionado limita o teste a um produto.'
        elif self.profile is None or self.profile.get('teste_unitario', True):
            message = 'Teste unitário. Confira e grave um produto no Mobility.'
        else:
            message = 'Confira e grave cada produto no Mobility antes de avançar.'
        self.mode_hint.set(message)
        self.start.configure(text='Iniciar lote' if automatic else 'Preparar cadastro')

    def label(self,parent,text='',size=10,bold=False,color=None,bg=None,variable=None,**kw):
        family = self.heading_font if bold and size >= 11 else self.body_font
        opts=dict(font=(family,size,'bold' if bold else 'normal'),fg=color or C['text'],bg=bg or C['surface'],anchor='w',justify='left')
        opts.update(kw)
        if variable is not None: opts['textvariable']=variable
        else: opts['text']=text
        return tk.Label(parent,**opts)

    def button(self, parent, text, command, primary=False, tone='neutral', background=None):
        tone = 'primary' if primary else tone
        background = background or C['surface']
        name = '{}{}.Mobility.TButton'.format(tone, background[1:])
        if name not in self.button_images:
            self.style_control(name, tone, background)
        return ttk.Button(parent, text=text, command=command, style=name, takefocus=True)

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
        self.style_control('Segment.Mobility.TRadiobutton', 'neutral', C['bg'])
        self.style.configure('Mobility.Treeview', font=(self.body_font,10), rowheight=29, background=C['surface'], fieldbackground=C['surface'], foreground=C['text'], borderwidth=0)
        self.style.configure('Mobility.Treeview.Heading', font=(self.body_font,9,'bold'), background=C['raised'], foreground=C['muted'], padding=6, relief='flat')
        self.style.map('Mobility.Treeview', background=[('selected',C['selected'])], foreground=[('selected',C['selected_ink'])])
        self.style.configure('Mobility.Horizontal.TProgressbar', background=C['accent'], troughcolor=C['raised'], bordercolor=C['raised'], lightcolor=C['accent'], darkcolor=C['accent'], thickness=9)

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
            if elapsed >= 1 or not client_animation_enabled():
                self.bar['value'] = target
                return
            self.bar['value'] = start + (target - start) * motion_ease_enter(elapsed)
            self.progress_animation = self.root.after(16, frame)

        frame()

    def log_event(self,message,kind='info'):
        self.history.configure(state='normal'); self.history.insert('end',time.strftime('%H:%M:%S')+'  '+message+'\n',kind)
        if int(self.history.index('end-1c').split('.')[0])>250: self.history.delete('1.0','2.0')
        self.history.see('end'); self.history.configure(state='disabled')

    def feedback(self,message,kind='info'):
        palette={'info':(C['blue_bg'],C['accent']),'success':(C['green_bg'],C['success']),'failure':(C['red_bg'],C['danger']),'warning':(C['amber_bg'],C['amber'])}
        bg,fg=palette[kind]; self.status.set(message); self.footer.configure(bg=bg); self.footer_label.configure(bg=bg,fg=fg)
        self.log_event(message,kind)

    def callback_error(self,exc,value,tb):
        path=save_error(''.join(traceback.format_exception(exc,value,tb)))
        try: self.feedback('Erro de interface: {} | {}'.format(value,path),'failure')
        except Exception: pass
        messagebox.showerror('Falha na interface','{}\n\nDiagnóstico: {}'.format(value,path),parent=self.root)

    def counts(self):
        states=list(self.states.values()); total=len(states)
        d={'total':total,'pending':states.count('pending'),'success':states.count('success'),'failure':states.count('failure'),'active':states.count('active')+states.count('review'),'cancelled':states.count('cancelled')}
        for k,v in d.items(): self.values[k].set(str(v))
        done=d['success']+d['failure']+d['cancelled']; self.progress.set('{} de {} finalizados'.format(done,total)); self.update_progress(100.0*done/total if total else 0)

    def set_row(self,line,state,text):
        iid=str(line)
        if self.table.exists(iid):
            self.states[line] = state
            self.table.set(iid, 'etapa', text)
            self.table.item(iid, tags=(state,))
            if state == 'active':
                self.table.see(iid)
            self.counts()

    def reset_rows(self):
        for line, item in self.batch:
            self.states[line] = 'pending'
            self.table.set(str(line), 'etapa', 'Pendente')
            self.table.item(str(line), tags=('pending',))
        self.active_line = None
        self.counts()

    def create(self):
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.xlsx',initialfile='produtos.xlsx',filetypes=[('Excel','*.xlsx')])
        if path:
            try: template(Path(path)); self.feedback('Modelo criado: '+Path(path).name,'success')
            except Exception as e: self.feedback(str(e),'failure')

    def load(self):
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Excel','*.xlsx')])
        if not path: return
        try: batch=read_batch(Path(path))
        except Exception as e:
            self.feedback('Excel inválido: '+str(e),'failure'); messagebox.showerror('Confira a planilha',str(e),parent=self.root); return
        self.excel=Path(path); self.batch=batch; self.states={}; self.active_line=None; self.log_path=None
        children=self.table.get_children()
        if children: self.table.delete(*children)
        for line,item in batch:
            self.table.insert('','end',iid=str(line),values=('Pendente',line)+tuple(item.values()),tags=('pending',)); self.states[line]='pending'
        self.file_var.set(self.excel.name); self.report_var.set('Nenhum relatório'); self.open_report.configure(state='disabled'); self.counts(); self.start.configure(state='normal'); self.feedback('{} produto(s) carregado(s).'.format(len(batch)),'success')

    def choose_profile(self):
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Perfil Mobility','*.json')])
        if not path: return
        try:
            with Path(path).open('r',encoding='utf-8-sig') as f: config=json.load(f)
            Profile(config)
        except Exception as e: self.feedback('Perfil inválido: '+str(e),'failure'); return
        self.profile=config; self.profile_var.set(Path(path).name+' | '+('novos habilitados' if config.get('permitir_novos') else 'só existentes')); self.update_mode(); self.feedback('Perfil selecionado.','success')

    def show_report(self):
        if self.log_path is None: return
        try:
            if os.name=='nt': os.startfile(str(self.log_path),'open')
            else: raise RuntimeError('Abra o arquivo: '+str(self.log_path))
        except Exception:
            try:
                with self.log_path.open('r',encoding='utf-8') as f: data=f.read()
                win=tk.Toplevel(self.root); win.title('Relatório Mobility'); win.geometry('780x400'); box=tk.Text(win,wrap='word'); box.pack(fill='both',expand=True); box.insert('1.0',data); box.configure(state='disabled')
            except Exception as e: self.feedback(str(e),'failure')

    def run(self):
        if self.running or not self.batch:
            return
        automatic = self.mode.get() == 'automatic'
        config = self.profile if self.profile is not None else json.loads(PROFILE_EXAMPLE)
        if automatic and self.profile is None:
            config['teste_unitario'] = False
        if config.get('teste_unitario', True) and len(self.batch) != 1:
            self.feedback('Modo de teste. Use uma planilha com um único produto.', 'warning')
            return
        logs = prior_logs(self.excel)
        if logs:
            message = ('Foram encontrados {} relatório(s) anterior(es).\n\n'
                       'Repetir o lote pode somar o estoque novamente. Confira as gravações no Mobility. '
                       'Os relatórios anteriores serão preservados.\n\nRepetir o lote?').format(len(logs))
            self.feedback('Relatório anterior encontrado. Confira antes de repetir.', 'warning')
            if not messagebox.askyesno('Atenção à duplicação de estoque', message, icon='warning',
                                       parent=self.root, default='no'):
                return
            self.log_event('Operador autorizou nova tentativa.', 'warning')
        if automatic:
            message = ('Gravar {} produto(s) de {} sem confirmação por linha?\n\n'
                       'O lote atualiza estoque e preços. Mantenha o Mobility livre durante a execução. '
                       'Parar lote interrompe as próximas ações '
                       'e preserva as gravações já iniciadas.').format(len(self.batch), self.excel.name)
            if not messagebox.askyesno('Autorizar gravação automática', message, icon='warning',
                                       parent=self.root, default='no'):
                return
        self.reset_rows()
        self.log_path = None
        self.report_var.set('Preparando relatório')
        self.open_report.configure(state='disabled')
        self.stop_event = Event()
        self.decision = Queue()
        self.running = True
        self.reviewing = False
        for button in self.buttons + self.mode_controls + [self.start]:
            button.configure(state='disabled')
        self.stop.configure(state='normal')
        self.feedback('Conectando ao Mobility...')
        Thread(target=self.work, args=(config, bool(logs), automatic), daemon=True).start()

    def work(self, config, permission, automatic):
        def review(item, result):
            self.events.put(('review', review_text(item, result) + '\n\n' + review_instructions()))
            while not self.stop_event.is_set():
                try:
                    return self.decision.get(timeout=0.08)
                except Empty:
                    pass
            return False

        def notify(kind, line, message):
            self.events.put(('notify', (kind, line, message)))

        try:
            if read_batch(self.excel) != self.batch:
                raise ValueError('O Excel mudou. Abra novamente a planilha.')
            result = run_batch(self.excel, self.batch, config, review,
                               lambda line, stage:self.events.put(('stage', (line, stage))),
                               notify=notify, allow_existing_log=permission, automatic=automatic,
                               stop_event=self.stop_event)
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
                        self.set_row(line, 'active', stage)
                        self.feedback('Linha {} · {}'.format(line, stage))
                elif kind == 'notify':
                    self.update_line(*payload)
                elif kind == 'review':
                    if self.stop_event.is_set():
                        continue
                    self.reviewing = True
                    if self.active_line is not None:
                        self.set_row(self.active_line, 'review', 'Em revisão')
                    self.review_box.configure(state='normal')
                    self.review_box.delete('1.0', 'end')
                    self.review_box.insert('1.0', payload)
                    self.review_box.configure(state='disabled')
                    self.review_panel.pack(side='bottom', fill='x', before=self.table_card, pady=(SPACE_SM, 0))
                    self.root.lift()
                    self.feedback('Confira os valores no Mobility antes de gravar.', 'warning')
                elif kind in ('error', 'done', 'stopped'):
                    self.finish(kind, payload)
        finally:
            self.root.after(80, self.poll)

    def set_report(self, path):
        self.log_path = path
        self.report_var.set(path.name[:35] + ('…' if len(path.name) > 35 else ''))
        self.open_report.configure(state='normal')

    def update_line(self, event, line, message):
        if event == 'report':
            self.set_report(Path(message))
            return
        if event == 'line_start':
            self.active_line = line
            self.set_row(line, 'active', 'Em andamento')
            return
        state, label, severity = {
            'line_success': ('success', message, 'success'),
            'line_failure': ('failure', 'Falha', 'failure'),
            'line_uncertain': ('failure', 'Gravação a conferir', 'warning'),
            'line_review_stop': ('cancelled', 'Interrompido', 'warning'),
        }[event]
        self.set_row(line, state, label)
        self.active_line = None
        self.feedback('Linha {} · {}'.format(line, message), severity)

    def finish(self, kind, payload):
        self.running = False
        self.reviewing = False
        self.review_panel.pack_forget()
        for button in self.buttons + self.mode_controls + [self.start]:
            button.configure(state='normal')
        self.stop.configure(state='disabled')
        if kind == 'error':
            if self.active_line is not None:
                self.set_row(self.active_line, 'failure', 'Falha')
            self.active_line = None
            self.feedback(payload, 'failure')
        elif kind == 'stopped':
            self.report_var.set('Nenhum relatório')
            self.feedback(payload, 'warning')
        else:
            count, log, completed = payload
            self.set_report(log)
            if completed:
                self.feedback('Lote concluído. {} produto(s) confirmado(s).'.format(count), 'success')
            else:
                if self.status.get() == STOPPING:
                    self.feedback('Lote interrompido. Confira o estado do Mobility.', 'warning')
                self.log_event('Lote interrompido. Relatório preservado.', 'warning')

    def request_stop(self):
        if not self.running or self.stop_event.is_set():
            return
        self.stop_event.set()
        if self.reviewing:
            self.reviewing = False
            self.review_panel.pack_forget()
        self.stop.configure(state='disabled')
        self.feedback(STOPPING, 'warning')

    def answer(self):
        if self.reviewing and messagebox.askyesno(
                'Confirmar registro', 'Você já confirmou e verificou a gravação no Mobility?',
                parent=self.root, default='no'):
            self.reviewing = False
            self.review_panel.pack_forget()
            self.decision.put(True)

    def close(self):
        if self.running:
            self.request_stop()
            return
        self.root.destroy()


if __name__ == '__main__':
    try:
        if len(sys.argv)>1: cli()
        else:
            window=tk.Tk(); CadastroWindow(window); window.mainloop()
    except Exception as error:
        path=save_error(traceback.format_exc())
        print('Falha: {}\nDiagnostico: {}'.format(error,path),file=sys.stderr)
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,'{}\n\nDiagnostico: {}'.format(error,path),'SilviaStore - Erro de inicializacao',16)
        except Exception: pass
        sys.exit(1)
