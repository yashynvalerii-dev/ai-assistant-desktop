"""Read MENU/DIALOG bytes as data, never create UI or query a running application.

Used only for proposed policy evidence. Resource captions are NOT observed UIA Names.
"""
import struct
import copy

from object_repository.semantics import normalize_name, validate_policy

ROLES = {'menu-file': 2, 'menu-edit': 21, 'menu-format': 33, 'menu-view': 27, 'menu-help': 65}


def descendants(items):
    for item in items:
        yield item
        yield from descendants(item['children'])


def display_caption(raw):
    """Display resource caption only, NOT a translation or claim about UIA Name."""
    text = raw.split('\t', 1)[0]
    return text.replace('&&', '\0').replace('&', '').replace('\0', '&')


def prepare_policies(baseline, russian, english):
    """Main-only reviewed structural fallback; named discovery is a separate proposal."""
    if baseline.get('schemaVersion') != '0.2' or baseline.get('application', {}).get('id') != 'notepad':
        raise ValueError('EXPECTED_NOTEPAD_BASELINE_V02')
    rows = list(baseline['catalog'].values())
    root = [r for r in rows if r['type'] == 'Window' and not r['ancestorPath'] and all(s['count'] == 1 for s in r['pages'].values())]
    bars = [r for r in rows if r['type'] == 'MenuBar' and r['automationId'] == 'MenuBar' and r['className'] == '' and all(s['count'] == 1 for s in r['pages'].values())]
    menu_items = [r for r in rows if r['type'] == 'MenuItem' and r['automationId'] == '' and r['className'] == ''
                  and r['ancestorPath'] and r['ancestorPath'][-1] == ['MenuBar', 'MenuBar', '']]
    if len(root) != 1 or len(bars) != 1 or len(menu_items) != 1 or not all(s['count'] == 5 for s in menu_items[0]['pages'].values()):
        raise ValueError('BASELINE_MENUBAR_SCOPE_UNPROVEN')
    spec = {'kind': 'main', 'parent': None, 'trigger': None, 'returnTo': None,
            'relationConfirmed': True, 'staticContextConfirmed': False,
            'rootClass': root[0]['className'], 'nameRules': []}
    reviewed = {'schemaVersion': 'label-policy-1', 'contexts': {'main': spec}}
    proposed = copy.deepcopy(reviewed)
    names, resource_menus = [], {}
    for language, data in (('ru-RU', russian), ('en-US', english)):
        menus = data['menus'].get('1', [])
        if len(menus) != 5:
            raise ValueError('FIVE_RESOURCE_MENU_HEADINGS_REQUIRED')
        resource_menus[language] = {}
        for context, command in ROLES.items():
            matches = [m for m in menus if any(i['commandId'] == command for i in descendants(m['children']))]
            if len(matches) != 1:
                raise ValueError('RESOURCE_MENU_ROLE_AMBIGUOUS')
            menu = matches[0]
            resource_menus[language][context] = copy.deepcopy(menu)
            names.extend((menu['caption'], normalize_name(menu['caption'])[0]))
    proposed['contexts']['main']['staticContextConfirmed'] = True
    proposed['contexts']['main']['nameRules'] = [{
        'selector': {'type': 'MenuItem', 'automationId': '', 'className': '',
                     'parentType': 'MenuBar', 'parentAutomationId': 'MenuBar', 'directChildrenOnly': False},
        'allowedNames': sorted(set(names)), 'meaningConfirmed': False, 'underscoreAccelerators': False,
        'readShortcut': False, 'staticLabelConfirmed': False, 'noDynamicCommandsConfirmed': False}]
    validate_policy(reviewed)
    validate_policy(proposed)
    return reviewed, proposed, resource_menus


class Reader:
    def __init__(self, raw):
        if not isinstance(raw, bytes) or len(raw) > 1_000_000:
            raise ValueError('RESOURCE_BYTE_LIMIT')
        self.raw, self.pos = raw, 0

    def read(self, fmt):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.raw):
            raise ValueError('TRUNCATED_RESOURCE')
        result = struct.unpack_from(fmt, self.raw, self.pos)
        self.pos += size
        return result[0] if len(result) == 1 else result

    def align(self, boundary=4):
        self.pos = (self.pos + boundary - 1) & ~(boundary - 1)
        if self.pos > len(self.raw):
            raise ValueError('TRUNCATED_RESOURCE')

    def text(self, first=None):
        words = []
        word = self.read('<H') if first is None else first
        while word:
            words.append(word)
            if len(words) > 2048:
                raise ValueError('RESOURCE_STRING_LIMIT')
            word = self.read('<H')
        return struct.pack('<' + 'H' * len(words), *words).decode('utf-16-le')

    def sz_ord(self):
        value = self.read('<H')
        return {'ordinal': self.read('<H')} if value == 0xffff else self.text(value)


def parse_menu(raw):
    reader = Reader(raw)
    version, offset = reader.read('<HH')
    if version not in (0, 1):
        raise ValueError('UNSUPPORTED_MENU_VERSION')
    reader.pos = 4 + offset
    count = 0

    def level(depth=0):
        nonlocal count
        if depth > 12:
            raise ValueError('MENU_DEPTH_LIMIT')
        result = []
        while True:
            count += 1
            if count > 512:
                raise ValueError('MENU_NODE_LIMIT')
            if version == 0:
                flags = reader.read('<H')
                popup = bool(flags & 0x10)
                command = None if popup else reader.read('<H')
                caption = reader.text()
            else:
                reader.align()
                _, _, command, flags = reader.read('<IIIH')
                popup = bool(flags & 1)
                caption = reader.text()
                if popup:
                    reader.align()
                    reader.read('<I')
            item = {'caption': caption, 'commandId': command, 'children': []}
            if popup:
                item['children'] = level(depth + 1)
            result.append(item)
            if flags & 0x80:
                return result
    return level()


def parse_dialog(raw):
    reader = Reader(raw)
    extended = raw[:4] == b'\x01\x00\xff\xff'
    if extended:
        _, _, _, _, style, count, *_ = reader.read('<HHIIIHhhhh')
    else:
        style, _, count, *_ = reader.read('<IIHhhhh')
    if count > 128:
        raise ValueError('DIALOG_CONTROL_LIMIT')
    menu, window_class, title = reader.sz_ord(), reader.sz_ord(), reader.text()
    if style & 0x40:
        reader.read('<HHBB' if extended else '<H')
        reader.text()
    controls = []
    for _ in range(count):
        reader.align()
        if extended:
            _, _, control_style, _, _, _, _, control_id = reader.read('<IIIhhhhI')
        else:
            control_style, _, _, _, _, _, control_id = reader.read('<IIhhhhH')
        cls, caption = reader.sz_ord(), reader.sz_ord()
        extra = reader.read('<H')
        if extra:
            raise ValueError('DIALOG_EXTRA_DATA_UNSUPPORTED')
        controls.append({'id': control_id, 'class': cls, 'caption': caption, 'style': control_style})
    return {'caption': title, 'class': window_class, 'menu': menu, 'controls': controls}


def read_resources(path):
    """Existing pywin32 resource APIs; imports occur only for explicit offline reads."""
    import win32api
    library = win32api.LoadLibraryEx(str(path), 0, 0x2 | 0x20)
    try:
        result = {'menus': {}, 'dialogs': {}, 'errors': []}
        for typ, key, parser in ((4, 'menus', parse_menu), (5, 'dialogs', parse_dialog)):
            try:
                names = win32api.EnumResourceNames(library, typ)
            except Exception:
                names = []
            if len(names) > 128:
                raise ValueError('RESOURCE_COUNT_LIMIT')
            for name in names:
                try:
                    raw = win32api.LoadResource(library, typ, name)
                    result[key][str(name)] = parser(raw)
                except Exception as error:
                    result['errors'].append({'type': typ, 'id': str(name), 'code': type(error).__name__})
        return result
    finally:
        win32api.FreeLibrary(library)
