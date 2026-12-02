# Versão 4.3.4
"""SilviaStore - Cadastro no Mobility, adaptado para Python 3.4.4 (32 bits).
Dependencias: openpyxl 2.5.14, jdcal 1.4.1, et_xmlfile 1.0.1,
pywinauto 0.6.8, six 1.12.0, comtypes 1.1.7 e pywin32 221 (32 bits).
Execute com C:\\Python34\\python.exe cadastro_mobility.py
Modo manual por padrão. O modo automático requer autorização para o lote.
Calibre o perfil local antes de iniciar. Teste em ambiente seguro.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import traceback
import tempfile
import time
from contextlib import contextmanager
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
    ('grupo', ('Código do grupo (novo)', 26)),
    ('compra', ('Custo com impostos *', 24)),
    ('venda', ('Preço de venda *', 22)),
    ('ncm', ('NCM (novo)', 16)),
])
HEADERS = tuple(label for label, width in FIELDS.values())
LEGACY_HEADERS = tuple('Grupo (novo)' if key == 'grupo' else FIELDS[key][0] for key in FIELDS)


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
        if tuple(cell.value for cell in next(rows, ())) not in (HEADERS, LEGACY_HEADERS):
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
             'Estoque: {} → {} (+{})'.format(result['estoque_anterior'] or 'novo',
                                              result['estoque_enviado'], item['quantidade']),
             'Preço de custo com impostos: R$ {}'.format(item['compra']),
             'Preço de venda: R$ {}'.format(item['venda'])]
    if result['tipo'] == 'novo':
        lines.extend(('Grupo: {}'.format(item['grupo']), 'NCM: {}'.format(item['ncm'])))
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
def batch_lock(log):
    os.makedirs(str(log.parent), exist_ok=True)
    with (log.parent / 'cadastro.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('Já há outro cadastro do Mobility em execução neste usuário do Windows.')
        yield


def batch_history(log, batch, reasons=None):
    if not log.is_file():
        return {}
    expected = {item['codigo_barras'] for _, item in batch}
    states = {}
    allowed = {'em_andamento', 'em_revisao', 'confirmacao_automatica_iniciada',
               'gravacao_a_conferir', 'interrompido_pelo_operador', 'interrompido', 'confirmado'}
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
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError('O histórico do lote precisa ser conferido antes de continuar.') from error
    return states


UNCERTAIN = {'em_revisao', 'confirmacao_automatica_iniciada', 'gravacao_a_conferir'}


class BatchStopped(Exception):
    pass


class ConfirmationPending(Exception):
    pass


def run_batch(excel, batch, profile_path, review, report, notify=None,
              allow_existing_log=False, automatic=False, stop_event=None, resume=False):
    log = batch_log(batch)
    with batch_lock(log):
        history = batch_history(log, batch)
        if UNCERTAIN.intersection(history.values()):
            raise ValueError('Há gravação a conferir. Abra o histórico antes de uma nova tentativa.')
        if history and not resume:
            raise ValueError('Este lote já foi iniciado. Use Retomar pendentes na interface.')
        return run_pending(excel, batch, profile_path, review, report, notify,
                           allow_existing_log, automatic, stop_event, log, history)


def run_pending(excel, batch, profile_path, review, report, notify,
                allow_existing_log, automatic, stop_event, log, history):
    def check_stop():
        if stop_event is not None and stop_event.is_set():
            raise BatchStopped('Parada solicitada. Confira a edição atual no Mobility.')

    check_stop()
    if prior_logs(excel):
        if not allow_existing_log:
            raise ValueError('Confira os relatórios anteriores antes de repetir o lote.')
    if isinstance(profile_path, dict):
        profile = Profile(profile_path)
    else:
        with profile_path.open('r', encoding='utf-8-sig') as source:
            profile = Profile(json.load(source))
    pending = [(line, item) for line, item in batch if history.get(item['codigo_barras']) != 'confirmado']
    confirmed = len(batch) - len(pending)
    if not pending:
        return confirmed, log, True
    if profile.pilot and len(pending) != 1:
        raise ValueError('Primeiro teste: use um Excel com exatamente um produto.')
    profile.check_stop = check_stop
    app = connect(profile.executable)
    check_stop()
    profile.check_start(app)
    with log.open('a', encoding='utf-8') as journal:
        if notify is not None:
            notify('report', None, str(log))
        for line, item in pending:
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
                    record(journal, line, item, 'em_revisao')
                    confirmation_pending = True
                    if not review(item, result):
                        raise BatchStopped('Revisão interrompida. Confira a edição no Mobility.')
                    stage('Verificando a gravação no Mobility')
                    profile.verify_saved(app, item, result)
                    result['verificacao'] = 'releitura'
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
            message = 'Conferido no Mobility'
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
        if self.dialogs(app) or self.sector_picker(app) is not None:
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
            if name in ('compra', 'venda'):
                raise ValueError('Valor divergente em {}. Esperado: {!r}. Lido: {!r}. Não confirme.'
                                 .format(name, value, observed))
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

    def choose_group(self, app, form, barcode, code, stage):
        from pywinauto.keyboard import send_keys

        parent = form.wrapper_object()
        if self.sector_picker(app) is not None or not parent.is_enabled() or self.dialogs(app):
            raise ValueError('Resolva a janela pendente antes de selecionar o grupo.')
        self.verify(form, 'codigo_atual', barcode)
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
        stage('Pesquisando o grupo {} em Setores'.format(code))
        self.click_center(edit)
        self.check_stop()
        if not edit.has_keyboard_focus() or self.dialogs(app):
            raise ValueError('Foco indisponível no campo Pesquisa de grupo.')
        send_keys('{HOME}+{END}', pause=0.05)
        self.check_stop()
        if not edit.has_keyboard_focus():
            raise ValueError('Foco perdido no campo Pesquisa de grupo.')
        send_keys(str(int(code)), pause=0.05, vk_packet=False)
        if not self.matches('grupo', edit.window_text().strip(), code) or self.dialogs(app):
            raise ValueError('O Mobility não manteve o código {} no campo Pesquisa.'.format(code))

        ok = self.locate_control(sectors, 'OK de Setores', {'class_name': 'TAdvGlowButton'},
                                 [463, 455, 563, 493], timeout=4, window_size=(675, 516))
        if not re.fullmatch(r'Ok\s*\(F11\)', ok.window_text().replace('&', '').strip(), re.IGNORECASE):
            raise ValueError('O botão OK (F11) não foi identificado em Setores.')
        if self.dialogs(app):
            raise ValueError('Diálogo inesperado durante a pesquisa do grupo.')
        self.click_center(ok)
        if not self.wait_for(lambda: self.sector_picker(app) is None and parent.is_enabled(), 4):
            raise ValueError('O Mobility manteve Setores aberto após o OK.')
        if form.wrapper_object().handle != parent.handle or self.dialogs(app):
            raise ValueError('O formulário do produto mudou durante a seleção do grupo.')

        stage('Conferindo o produto e o grupo na aba Cadastro')
        # O Mobility pode exibir Custos ao fechar Setores. Código e grupo ficam em Cadastro.
        self.tab(form, 'cadastro')
        if form.wrapper_object().handle != parent.handle or not parent.is_enabled() or self.dialogs(app):
            raise ValueError('O formulário do produto mudou ao voltar à aba Cadastro.')
        self.verify(form, 'codigo_atual', barcode)
        self.verify(form, 'grupo', code)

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
            if not re.fullmatch(r'[0-9]+', item['grupo']) or not int(item['grupo']):
                raise ValueError('Código do grupo (novo): informe na coluna D um código de grupo '
                                 'cadastrado no Mobility, maior que zero.')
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
        stage('Preenchendo o estoque')
        self.write(form, 'estoque', stock)
        if is_new:
            stage('Selecionando o grupo em Setores')
            self.choose_group(app, form, item['codigo_barras'], item['grupo'], stage)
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
        self.tab(form,'cadastro')
        self.verify(form,'codigo_atual',item['codigo_barras'])
        self.verify(form,'estoque',stock)
        if is_new:
            self.verify(form,'descricao',item['descricao'])
            self.verify(form,'grupo',item['grupo'])
        self.tab(form,'custos')
        self.verify(form,'compra',item['compra'])
        self.verify(form,'venda',item['venda'])
        if is_new:
            self.verify(form, 'ncm', item['ncm'])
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
        root.title('SilviaStore | Cadastro de produtos 4.3.2')
        root.configure(bg=C['bg'])
        width = min(1240, root.winfo_screenwidth()-50)
        height = min(680, root.winfo_screenheight()-100)
        root.geometry('{}x{}'.format(width,height))
        root.minsize(760, 500)
        self.events = Queue(); self.decision = Queue()
        self.running = False; self.reviewing = False
        self.stop_event = Event()
        self.mode = tk.StringVar(root, 'manual')
        self.progress_animation = None
        self.progress_target = 0
        installed = {family.lower(): family for family in font.families(root)}
        native_font = installed.get('segoe ui') or font.Font(root=root, name='TkDefaultFont',
                                                           exists=True).actual('family')
        self.body_font = installed.get('inter', native_font)
        self.heading_font = installed.get('inter tight', self.body_font)
        self.excel = None; self.batch = []; self.states = {}; self.active_line = None
        self.profile = None; self.log_path = None
        self.status = tk.StringVar(root, 'Abra um Excel para começar.')
        self.profile_var = tk.StringVar(root, 'Integrado · novos habilitados')
        self.progress = tk.StringVar(root, '0 de 0 gravados')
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
        self.label(brand,'Produtos  /  Importação Mobility',9,color=C['muted'],bg=C['nav']).pack(anchor='w')
        self.stop = self.button(top, 'Parar lote', self.request_stop, tone='danger', background=C['nav'])
        self.stop.pack(side='right', padx=SPACE_LG)
        self.stop.configure(state='disabled')

        self.footer = tk.Frame(root, bg=C['blue_bg'])
        self.footer.pack(fill='x', side='bottom')
        self.footer_label = self.label(self.footer, variable=self.status, size=10,
                                       color=C['accent'], bg=C['blue_bg'], wraplength=width-48,
                                       padx=16, pady=8)
        self.footer_label.pack(fill='x')
        self.footer_label.bind('<Configure>',
                               lambda event: self.footer_label.configure(wraplength=max(100, event.width-32)))

        body = tk.Frame(root, bg=C['bg'])
        body.pack(fill='both', expand=True, padx=24, pady=12)
        self.step = tk.StringVar(root)
        self.label(body, variable=self.step, size=10, bold=True, color=C['accent'],
                   bg=C['bg']).pack(anchor='w', pady=(0, 4))
        self.page_title = tk.StringVar(root)
        self.heading = self.label(body, variable=self.page_title, size=21, bold=True, bg=C['bg'])
        self.heading.pack(anchor='w', pady=(0, 12))
        self.page_area = tk.Frame(body, bg=C['bg'])
        self.page_area.pack(fill='both', expand=True)
        self.page_order = ('Planilha', 'Conferência', 'Cadastro', 'Resultado')
        self.pages = {name: tk.Frame(self.page_area, bg=C['bg']) for name in self.page_order}
        self.current_page = None

        sheet = self.pages['Planilha']
        upload = self.card(sheet)
        upload.pack(fill='x')
        self.label(upload, 'Planilha de produtos', 14, True).pack(anchor='w', padx=16, pady=(16, 4))
        self.label(upload, 'Abra um arquivo .xlsx preenchido na aba Produtos.',
                   color=C['muted']).pack(anchor='w', padx=16)
        file_actions = tk.Frame(upload, bg=C['surface'])
        file_actions.pack(fill='x', padx=16, pady=16)
        self.open_excel = self.button(file_actions, 'Abrir Excel', self.load, True)
        self.open_excel.pack(side='left', padx=(0, 8))
        self.button(file_actions, 'Baixar modelo', self.create).pack(side='left')
        advanced = ttk.Frame(sheet)
        advanced.pack(fill='x', pady=12)
        self.advanced = tk.Frame(sheet, bg=C['bg'])
        self.button(advanced, 'Configurações avançadas', self.toggle_advanced,
                    background=C['raised']).pack(anchor='w')
        self.label(self.advanced, variable=self.profile_var, bg=C['bg']).pack(anchor='w', pady=4)
        self.button(self.advanced, 'Selecionar perfil', self.choose_profile,
                    background=C['bg']).pack(anchor='w')

        check = self.pages['Conferência']
        self.check_info = tk.StringVar(root)
        self.label(check, variable=self.check_info, bg=C['bg'],
                   color=C['muted']).pack(anchor='w', pady=(0, 8))
        self.mode_hint = tk.StringVar(root)
        modes = tk.Frame(check, bg=C['bg'])
        modes.pack(fill='x', pady=(0, 4))
        for value, title in (('manual', 'Com confirmação'), ('automatic', 'Automático')):
            ttk.Radiobutton(modes, text=title, value=value, variable=self.mode, takefocus=True,
                            command=self.update_mode,
                            style='Segment.Mobility.TRadiobutton').pack(side='left', padx=(0, 8))
        self.label(check, variable=self.mode_hint, size=9, color=C['muted'],
                   bg=C['bg']).pack(anchor='w', pady=(0, 8))
        check_actions = tk.Frame(check, bg=C['bg'])
        check_actions.pack(fill='x', side='bottom', pady=(8, 0))
        self.button(check_actions, 'Voltar', lambda: self.show_page('Planilha', self.open_excel),
                    background=C['bg']).pack(side='left')
        self.start = self.button(check_actions, 'Iniciar cadastro', self.run, True, background=C['bg'])
        self.start.pack(side='right')
        self.check_table = self.make_table(check, False)

        running = self.pages['Cadastro']
        live = self.card(running)
        live.pack(fill='x')
        self.current_item = tk.StringVar(root)
        self.live_stage = tk.StringVar(root)
        self.label(live, variable=self.current_item, size=16, bold=True).pack(anchor='w', padx=16, pady=(12, 4))
        self.label(live, variable=self.live_stage, color=C['muted']).pack(anchor='w', padx=16)
        self.label(live, variable=self.progress, color=C['muted']).pack(anchor='w', padx=16, pady=(8, 2))
        self.bar = ttk.Progressbar(live, style='Mobility.Horizontal.TProgressbar', maximum=100)
        self.bar.pack(fill='x', padx=16, pady=(0, 12))

        self.review_panel = Panel(running, C['amber_bg'], C['border'], C['bg'])
        self.label(self.review_panel, 'Confira no Mobility', 13, True, C['amber'],
                   C['amber_bg']).pack(anchor='w', padx=16, pady=(10, 2))
        review_content = tk.Frame(self.review_panel, bg=C['amber_bg'])
        review_content.pack(fill='both', expand=True, padx=16)
        self.review_box = tk.Text(review_content, height=7, wrap='word', font=(self.body_font, 10),
                                  bg=C['amber_bg'], fg=C['text'], relief='flat', state='disabled')
        review_scroll = ttk.Scrollbar(review_content, command=self.review_box.yview)
        self.review_box.configure(yscrollcommand=review_scroll.set)
        review_scroll.pack(side='right', fill='y')
        self.review_box.pack(side='left', fill='both', expand=True)
        review_actions = tk.Frame(self.review_panel, bg=C['amber_bg'])
        review_actions.pack(fill='x', padx=16, pady=12)
        self.review_approve = self.button(review_actions, 'Verificar gravação', self.answer, True,
                                          background=C['amber_bg'])
        self.review_approve.pack(side='right')

        result = self.pages['Resultado']
        self.result_summary = tk.StringVar(root)
        self.label(result, variable=self.result_summary, size=11, bold=True,
                   bg=C['bg']).pack(anchor='w', pady=(0, 8))
        result_actions = tk.Frame(result, bg=C['bg'])
        result_actions.pack(fill='x', side='bottom', pady=(8, 0))
        self.button(result_actions, 'Outra planilha', self.new_sheet, background=C['bg']).pack(side='left')
        self.open_report = self.button(result_actions, 'Abrir relatório', self.show_report,
                                       background=C['bg'])
        self.open_report.pack(side='left', padx=8)
        self.open_report.configure(state='disabled')
        self.resume_button = self.button(result_actions, 'Retomar pendentes', lambda: self.run(True),
                                         True, background=C['bg'])
        self.resume_button.pack(side='right')
        self.result_detail = tk.StringVar(root)
        detail = self.label(result, variable=self.result_detail, bg=C['bg'], color=C['muted'])
        detail.pack(side='bottom', fill='x', pady=(6, 0))
        detail.bind('<Configure>', lambda event: detail.configure(wraplength=event.width))
        self.table = self.make_table(result, True)
        self.update_mode()
        self.show_page('Planilha', self.open_excel)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind('<Escape>', lambda event:self.request_stop())
        self.poll_job = root.after(80,self.poll)
        if EXCEL_ERROR is not None:
            self.feedback('Dependência Excel indisponível: '+EXCEL_ERROR,'failure')

    def show_page(self, name, focus=None):
        if self.current_page is not None:
            self.pages[self.current_page].pack_forget()
        self.current_page = name
        self.pages[name].pack(fill='both', expand=True)
        index = self.page_order.index(name) + 1
        self.step.set('{} de 4  ·  {}'.format(index, name))
        self.page_title.set({
            'Planilha': 'Selecionar planilha',
            'Conferência': 'Conferir lote',
            'Cadastro': 'Cadastrar produtos',
            'Resultado': 'Resultado do lote',
        }[name])
        if focus is not None:
            focus.focus_set()

    def toggle_advanced(self):
        if self.advanced.winfo_manager():
            self.advanced.pack_forget()
        else:
            self.advanced.pack(fill='x')

    def new_sheet(self):
        self.show_page('Planilha', self.open_excel)
        self.feedback('Abra uma planilha para começar.')

    def make_table(self, parent, result):
        frame = self.card(parent)
        frame.pack(fill='both', expand=True)
        inset = tk.Frame(frame, bg=C['surface'])
        inset.pack(fill='both', expand=True, padx=10, pady=10)
        inset.columnconfigure(0, weight=1)
        inset.rowconfigure(0, weight=1)
        fields = ('etapa', 'linha', 'codigo_barras', 'descricao') if result else ('linha',) + tuple(FIELDS)
        table = ttk.Treeview(inset, columns=fields, show='headings', height=5,
                             selectmode='browse', style='Mobility.Treeview')
        labels = {'etapa': ('Status', 170), 'linha': ('Linha', 50)}
        labels.update({key: (label.replace(' *', ''), max(100, min(245, width * 6)))
                       for key, (label, width) in FIELDS.items()})
        for key in fields:
            title, width = labels[key]
            table.heading(key, text=title)
            table.column(key, width=width, minwidth=45, stretch=(key == 'descricao'))
        vertical = ttk.Scrollbar(inset, orient='vertical', command=table.yview)
        horizontal = ttk.Scrollbar(inset, orient='horizontal', command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        if result:
            table.tag_configure('success', background=C['green_bg'], foreground=C['success'])
            table.tag_configure('failure', background=C['red_bg'], foreground=C['danger'])
            table.tag_configure('uncertain', background=C['amber_bg'], foreground=C['amber'])
            table.bind('<<TreeviewSelect>>', self.show_row_detail)
        return table

    def show_row_detail(self, event=None):
        selection = self.table.selection()
        if selection:
            line = int(selection[0])
            self.result_detail.set(self.row_details.get(line, 'Linha {}.'.format(line)))

    def update_mode(self):
        automatic = self.mode.get() == 'automatic'
        pilot = self.profile is None or self.profile.get('teste_unitario', True)
        if automatic:
            message = 'Grava e verifica os itens sem aprovação por linha.'
        else:
            message = 'Grave cada produto no Mobility. O aplicativo confere a gravação.'
        if pilot:
            message += ' O perfil atual permite testar um produto por vez.'
        self.mode_hint.set(message)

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
        self.progress.set('{} de {} gravados'.format(saved, total))
        self.update_progress(100.0 * saved / total if total else 0)
        self.result_summary.set('Gravados {}   ·   Pendentes {}   ·   Falhas {}   ·   Gravação a conferir {}'.format(
            saved, pending, failed, uncertain))

    def set_row(self, line, state, label, message=None):
        iid = str(line)
        if self.table.exists(iid):
            self.states[line] = state
            self.table.set(iid, 'etapa', label)
            self.table.item(iid, tags=(state,))
            self.row_details[line] = 'Linha {} · {}'.format(line, message or label)
            self.counts()

    def restore_history(self):
        log = batch_log(self.batch)
        if log.is_file():
            self.set_report(log)
        else:
            self.log_path = None
            self.open_report.configure(state='disabled')
        reasons = {}
        history = batch_history(log, self.batch, reasons)
        self.start.configure(state=('disabled' if history else 'normal'))
        for line, item in self.batch:
            code = item['codigo_barras']
            status = history.get(code)
            if status == 'confirmado':
                self.set_row(line, 'success', 'Gravado')
            elif status in UNCERTAIN and self.states[line] != 'uncertain':
                self.set_row(line, 'uncertain', 'Gravação a conferir',
                             reasons[code] or 'Confira no Mobility e consulte o relatório antes de repetir.')
            elif status == 'interrompido' and self.states[line] != 'failure':
                self.set_row(line, 'failure', 'Falha', reasons[code])
        self.resume_button.configure(state=('normal' if history and
                                             not UNCERTAIN.intersection(history.values()) and
                                             any(state != 'success' for state in self.states.values())
                                             else 'disabled'))
        return history

    def create(self):
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.xlsx',initialfile='produtos.xlsx',filetypes=[('Excel','*.xlsx')])
        if path:
            try: template(Path(path)); self.feedback('Modelo criado: '+Path(path).name,'success')
            except Exception as e: self.feedback(str(e),'failure')

    def load(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[('Excel', '*.xlsx')])
        if not path:
            return
        try:
            batch = read_batch(Path(path))
        except Exception as error:
            self.feedback('Confira os dados da planilha.', 'failure')
            messagebox.showerror('Confira a planilha', str(error), parent=self.root)
            return
        self.excel = Path(path)
        self.batch = batch
        self.items_by_line = dict(batch)
        self.states = {}
        self.row_details = {}
        self.result_detail.set('')
        for table in (self.check_table, self.table):
            children = table.get_children()
            if children:
                table.delete(*children)
        for line, item in batch:
            self.check_table.insert('', 'end', iid=str(line), values=(line,) + tuple(item.values()))
            self.table.insert('', 'end', iid=str(line),
                              values=('Pendente', line, item['codigo_barras'], item['descricao']))
            self.states[line] = 'pending'
        self.counts()
        info = '{}  ·  {} produto(s)'.format(self.excel.name, len(batch))
        if prior_logs(self.excel):
            info += '  ·  Relatório de versão anterior encontrado'
        self.check_info.set(info)
        self.start.configure(state='normal')
        try:
            history = self.restore_history()
        except ValueError as error:
            self.resume_button.configure(state='disabled')
            self.show_page('Resultado', self.open_report)
            self.feedback(str(error), 'failure')
            return
        if history:
            self.show_page('Resultado', self.open_report)
            self.feedback('Histórico encontrado para este lote.', 'warning')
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
        if self.log_path is None: return
        try:
            if os.name=='nt': os.startfile(str(self.log_path),'open')
            else: raise RuntimeError('Abra o arquivo: '+str(self.log_path))
        except Exception:
            try:
                with self.log_path.open('r',encoding='utf-8') as f: data=f.read()
                win=tk.Toplevel(self.root); win.title('Relatório Mobility'); win.geometry('780x400'); box=tk.Text(win,wrap='word'); box.pack(fill='both',expand=True); box.insert('1.0',data); box.configure(state='disabled')
            except Exception as e: self.feedback(str(e),'failure')

    def run(self, resume=False):
        if self.running or not self.batch:
            return
        automatic = self.mode.get() == 'automatic'
        config = self.profile if self.profile is not None else json.loads(PROFILE_EXAMPLE)
        logs = prior_logs(self.excel)
        try:
            history = batch_history(batch_log(self.batch), self.batch)
        except ValueError as error:
            self.feedback(str(error), 'failure')
            return
        pending = sum(history.get(item['codigo_barras']) != 'confirmado' for _, item in self.batch)
        if not pending or UNCERTAIN.intersection(history.values()) or (history and not resume):
            self.feedback('Confira o histórico do lote antes de continuar.', 'warning')
            return
        if config.get('teste_unitario', True) and pending != 1:
            self.feedback('Modo de teste. Use uma planilha com um único produto pendente.', 'warning')
            return
        if logs:
            message = ('Foram encontrados {} relatório(s) da versão anterior.\n\n'
                       'Confira no Mobility se esta entrada já foi gravada. Repeti-la pode somar '
                       'o estoque novamente. Deseja continuar?').format(len(logs))
            if not messagebox.askyesno('Histórico da versão anterior', message, icon='warning',
                                       parent=self.root, default='no'):
                return
        if automatic:
            message = ('Gravar {} produto(s) de {} sem confirmação por linha?\n\n'
                       'Mantenha o Mobility livre durante o lote. Parar lote interrompe as '
                       'próximas ações. Uma gravação já iniciada pode ser concluída.').format(
                           pending, self.excel.name)
            if not messagebox.askyesno('Autorizar gravação automática', message, icon='warning',
                                       parent=self.root, default='no'):
                return
        for line, item in self.batch:
            if history.get(item['codigo_barras']) != 'confirmado':
                self.set_row(line, 'pending', 'Pendente')
        self.active_line = None
        self.stop_event = Event()
        self.decision = Queue()
        self.running = True
        self.reviewing = False
        self.stop.configure(state='normal')
        self.current_item.set('Aguardando primeiro produto')
        self.live_stage.set('Conectando ao Mobility…')
        self.show_page('Cadastro', self.stop)
        self.feedback('Conectando ao Mobility…')
        Thread(target=self.work, args=(config, bool(logs), automatic, resume), daemon=True).start()

    def work(self, config, permission, automatic, resume):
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
                               stop_event=self.stop_event, resume=resume)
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
                    self.review_panel.pack(fill='both', expand=True, pady=(SPACE_MD, 0))
                    self.root.lift()
                    self.review_approve.focus_set()
                    self.feedback('Confira os valores no Mobility antes de gravar.', 'warning')
                elif kind in ('error', 'done', 'stopped'):
                    self.finish(kind, payload)
        finally:
            self.poll_job = self.root.after(80, self.poll)

    def set_report(self, path):
        self.log_path = path
        self.open_report.configure(state='normal')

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
            return
        state, label, severity = {
            'line_success': ('success', 'Gravado', 'success'),
            'line_failure': ('failure', 'Falha', 'failure'),
            'line_uncertain': ('uncertain', 'Gravação a conferir', 'warning'),
            'line_review_stop': ('cancelled', 'Interrompido', 'warning'),
        }[event]
        self.set_row(line, state, label, message)
        self.active_line = None
        self.feedback('Linha {} · {}'.format(line, message), severity)

    def finish(self, kind, payload):
        self.running = False
        self.reviewing = False
        self.review_panel.pack_forget()
        self.stop.configure(state='disabled')
        if kind == 'error':
            if self.active_line is not None:
                self.set_row(self.active_line, 'failure', 'Falha', payload)
            self.active_line = None
            self.feedback(payload, 'failure')
        elif kind == 'stopped':
            self.feedback(payload, 'warning')
        else:
            count, log, completed = payload
            self.set_report(log)
            if completed:
                self.feedback('Lote concluído. {} produto(s) confirmado(s).'.format(count), 'success')
            elif self.status.get() == STOPPING:
                self.feedback('Lote interrompido. Confira o estado do Mobility.', 'warning')
        try:
            self.restore_history()
        except ValueError as error:
            self.resume_button.configure(state='disabled')
            self.feedback(str(error), 'failure')
        self.show_page('Resultado', self.table)

    def request_stop(self):
        if not self.running or self.stop_event.is_set():
            return
        self.stop_event.set()
        if self.reviewing:
            self.reviewing = False
            self.review_panel.pack_forget()
        self.stop.configure(state='disabled')
        self.live_stage.set(STOPPING)
        self.feedback(STOPPING, 'warning')

    def answer(self):
        if self.reviewing:
            self.reviewing = False
            self.review_panel.pack_forget()
            self.live_stage.set('Verificando a gravação no Mobility…')
            self.stop.focus_set()
            self.decision.put(True)

    def close(self):
        if self.running:
            self.request_stop()
            return
        self.root.after_cancel(self.poll_job)
        if self.progress_animation is not None:
            self.root.after_cancel(self.progress_animation)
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
