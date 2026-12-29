#!/usr/bin/env python3
"""Lê historias/<nome>/cenas.yaml e gera saida/<nome>/<nome>.mp4

Uso:
  python render.py exemplo                 vídeo final (1080p, 30 fps)
  python render.py exemplo --previa        rápido (540p, 15 fps)
  python render.py exemplo --contato       só a folha de conferência
  python render.py exemplo --validar       só confere o YAML
  python render.py exemplo --sem-tts       não gera voz (vídeo sem narração)
"""
import argparse, asyncio, math, os, re, subprocess, sys, wave
from pathlib import Path
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'engine'))
import cairo
from engine import *
import engine as EN
import western as WS

SR = 44100

# ------------------------------------------------------------------ vocabulário
CLIMAS = {'entardecer': 'dusk', 'noite': 'night', 'dia': 'day', 'dourado': 'gold'}
POSES_PT = {'parado': 'idle', 'cintura': 'hips', 'bracos_cruzados': 'cross', 'apontando': 'point',
            'duvida': 'shrug', 'pensando': 'think', 'acenando': 'wave', 'bracos_para_cima': 'up',
            'triste': 'sad', 'segurando': 'hold', 'apresentando': 'present'}
EXPR_PT = {'neutro': 'neutral', 'feliz': 'happy', 'preocupado': 'worried', 'bravo': 'angry',
           'esperto': 'sly', 'pensativo': 'think', 'triste': 'sad', 'surpreso': 'shock'}
ICONES = {'dinheiro': 'money', 'saco': 'bag', 'casa': 'house', 'coracao': 'heart', 'escudo': 'shield',
          'relogio': 'clock', 'trofeu': 'trophy', 'balanca': 'scale', 'pergunta': 'question',
          'conta': 'bill', 'alerta': 'warning', 'celular': 'phone', 'maleta': 'briefcase',
          'engrenagem': 'gear', 'livro': 'book', 'cadeado': 'lock', 'acordo': 'handshake'}
FORMATOS = {'16x9': (1920, 1080), '9x16': (1080, 1920)}
LARG, ALT = 1920, 1080
CENARIOS = ['babel', 'arca', 'criacao', 'cova', 'palacio', 'santuario', 'quarto_antigo', 'vale', 'lago', 'praia', 'velho_oeste', 'acampamento', 'silhueta', 'sala', 'escritorio', 'rua', 'jantar', 'palco', 'telhado', 'liso']
ELEMENTOS = {
    # tipo: (obrigatórios, opcionais, som)
    'nome':     (['titulo', 'x', 'y'], ['sub'], 'pop'),
    'carimbo':  (['texto', 'x', 'y'], [], 'thud'),
    'balao':    (['texto', 'quem'], ['ate', 'pensamento', 'x', 'y'], 'pop'),
    'legenda':  (['texto'], ['ate', 'y'], 'swish'),
    'titulo':   (['texto', 'x', 'y'], ['ate', 'tamanho'], 'boom'),
    'icone':    (['icone', 'x', 'y'], ['ate', 'tamanho'], 'pop'),
    'contador': (['para', 'x', 'y'], ['de', 'prefixo'], 'coins'),
    'cartao':   (['titulo', 'linhas', 'x', 'y'], ['ate'], 'paper'),
    'estrelas': (['titulo', 'x', 'y'], ['nota'], 'ding'),
}
CHAVES_CENA = {'cenario', 'clima', 'narracao', 'duracao', 'personagens', 'elementos', 'placas', 'cavaleiros', 'zoom', 'barcos', 'rede', 'pedra', 'chamado', 'leoes', 'tampa', 'dia', 'surge', 'fase'}
CHAVES_PERSONAGEM = {'id', 'quem', 'x', 'y', 'escala', 'pose', 'expressao', 'virado', 'falando', 'gestos', 'expressoes', 'capacete', 'lanca', 'funda', 'cair', 'deitado', 'andar', 'coroa', 'ajoelhado', 'olhos_fechados'}
CHAVES_NOVO = {'base', 'pele', 'cabelo', 'cor_cabelo', 'camisa', 'casaco', 'calca', 'sapato', 'chapeu', 'faixa',
               'lenco', 'gravata', 'bigode', 'barba', 'oculos', 'coldre', 'estrela', 'vestido', 'tunica', 'barba_cheia', 'feminino', 'crianca', 'gordo'}


class Erro(Exception):
    pass


def tempo(v, dur):
    """Aceita segundos (2.5) ou porcentagem da cena ("40%")."""
    if isinstance(v, str) and v.strip().endswith('%'):
        return float(v.strip()[:-1]) / 100 * dur
    return float(v)


def criar_personagens(novos):
    cores = {'cor_cabelo': 'hair_col', 'camisa': 'shirt', 'casaco': 'jacket', 'calca': 'pants', 'sapato': 'shoes',
             'chapeu': 'stetson', 'faixa': 'band', 'lenco': 'bandana', 'gravata': 'tie'}
    flags = {'bigode': 'mustache', 'barba': 'stubble', 'oculos': 'glasses', 'coldre': 'holster', 'estrela': 'star',
             'vestido': 'dress', 'tunica': 'tunic', 'barba_cheia': 'beard', 'feminino': 'female', 'crianca': 'chibi', 'gordo': 'chubby'}
    cabelos = {'curto': 'short', 'longo': 'long', 'cacheado': 'curly', 'coque': 'bun', 'careca': 'bald', 'penteado': 'slick'}
    for nome, d in (novos or {}).items():
        extra = set(d) - CHAVES_NOVO
        if extra: raise Erro(f'novos_personagens.{nome}: campos desconhecidos {sorted(extra)}')
        base = d.get('base', 'you')
        if base not in CAST: raise Erro(f'novos_personagens.{nome}: base "{base}" não existe')
        p = dict(CAST[base])
        if 'pele' in d:
            if d['pele'] not in SKINS: raise Erro(f'novos_personagens.{nome}: pele deve ser uma de {list(SKINS)}')
            p['skin'] = d['pele']
        if 'cabelo' in d:
            if d['cabelo'] not in cabelos: raise Erro(f'novos_personagens.{nome}: cabelo deve ser um de {list(cabelos)}')
            p['hair'] = cabelos[d['cabelo']]
        for pt, en in cores.items():
            if pt in d:
                if d[pt] in (None, False): p.pop(en, None)
                elif re.fullmatch(r'#?[0-9a-fA-F]{6}', str(d[pt])): p[en] = hexc(str(d[pt]))
                else: raise Erro(f'novos_personagens.{nome}.{pt}: use cor "#rrggbb" entre aspas')
        for pt, en in flags.items():
            if pt in d: p[en] = bool(d[pt])
        if p.get('tunic'): p['dress'] = True
        CAST[nome] = p


def validar(doc):
    if not isinstance(doc, dict) or not doc.get('cenas'):
        raise Erro('o arquivo precisa ter a lista "cenas"')
    criar_personagens(doc.get('novos_personagens'))
    if doc.get('formato', '16x9') not in FORMATOS: raise Erro('formato deve ser 16x9 ou 9x16')
    global LARG, ALT
    LARG, ALT = FORMATOS[doc.get('formato', '16x9')]
    for n, cena in enumerate(doc['cenas'], 1):
        onde = f'cena {n}'
        extra = set(cena) - CHAVES_CENA
        if extra: raise Erro(f'{onde}: campos desconhecidos {sorted(extra)}')
        if cena.get('cenario') not in CENARIOS: raise Erro(f'{onde}: cenario deve ser um de {CENARIOS}')
        if cena.get('clima', 'entardecer') not in CLIMAS: raise Erro(f'{onde}: clima deve ser um de {list(CLIMAS)}')
        if not cena.get('narracao') and not cena.get('duracao'): raise Erro(f'{onde}: informe "narracao" ou "duracao"')
        ids = set()
        for p in cena.get('personagens') or []:
            extra = set(p) - CHAVES_PERSONAGEM
            if extra: raise Erro(f'{onde}: personagem com campos desconhecidos {sorted(extra)}')
            if p.get('quem') not in CAST: raise Erro(f'{onde}: personagem "{p.get("quem")}" não existe. Há: {sorted(CAST)}')
            if 'x' not in p: raise Erro(f'{onde}: personagem {p["quem"]} sem "x"')
            poses = [p.get('pose', 'parado')] + [g[1] for g in p.get('gestos') or []]
            exprs = [p.get('expressao', 'neutro')] + [e[1] for e in p.get('expressoes') or []]
            for v in poses:
                if v not in POSES_PT: raise Erro(f'{onde}: pose "{v}" inválida. Há: {list(POSES_PT)}')
            for v in exprs:
                if v not in EXPR_PT: raise Erro(f'{onde}: expressão "{v}" inválida. Há: {list(EXPR_PT)}')
            ids.add(p.get('id', p['quem']))
        for e in cena.get('elementos') or []:
            tipo = e.get('tipo')
            if tipo not in ELEMENTOS: raise Erro(f'{onde}: tipo "{tipo}" inválido. Há: {list(ELEMENTOS)}')
            obrig, opc, _ = ELEMENTOS[tipo]
            falta = [k for k in obrig if k not in e]
            extra = set(e) - set(obrig) - set(opc) - {'tipo', 'em'}
            if falta: raise Erro(f'{onde}: elemento "{tipo}" sem {falta}')
            if extra: raise Erro(f'{onde}: elemento "{tipo}" com campos desconhecidos {sorted(extra)}')
            if tipo == 'icone' and e['icone'] not in ICONES: raise Erro(f'{onde}: ícone deve ser um de {list(ICONES)}')
            if tipo == 'balao' and e['quem'] not in ids: raise Erro(f'{onde}: balão de "{e["quem"]}", que não está na cena')


# ------------------------------------------------------------------ narração
def ler_audio(caminho):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(caminho), '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'],
                       capture_output=True)
    if r.returncode: raise Erro(f'não consegui ler o áudio {caminho}: {r.stderr.decode()[:200]}')
    return np.frombuffer(r.stdout, np.float32)


async def falar(texto, voz, ritmo, destino):
    import edge_tts
    for tentativa in range(3):
        try:
            await edge_tts.Communicate(texto, voz, rate=ritmo).save(str(destino))
            return
        except Exception as ex:
            if tentativa == 2:
                raise Erro(f'a voz automática falhou: {ex}. Rode de novo ou coloque os áudios na pasta "audio".')
            await asyncio.sleep(3 * (tentativa + 1))


def aparar(a):
    """Remove o silêncio do começo e do fim (a voz automática deixa quase 1 s no final)."""
    som_ = np.flatnonzero(np.abs(a) > 0.01)
    if not len(som_): return a
    return a[max(0, som_[0] - int(0.03*SR)):som_[-1] + int(0.08*SR)]


def narracoes(doc, pasta, saida, usar_tts):
    voz = doc.get('voz', 'pt-BR-AntonioNeural')
    out = []
    for n, cena in enumerate(doc['cenas'], 1):
        texto = (cena.get('narracao') or '').strip()
        proprios = [pasta / 'audio' / f'{n:02d}.{x}' for x in ('mp3', 'wav', 'm4a')]
        arq = next((a for a in proprios if a.exists()), None)
        if not arq and texto and usar_tts and voz != 'nenhuma':
            arq = saida / f'voz_{n:02d}.mp3'
            asyncio.run(falar(texto, voz, doc.get('ritmo', '+0%'), arq))
        out.append(aparar(ler_audio(arq)) if arq else None)
    return out


# ------------------------------------------------------------------ cenários
def chao(c, c1, c2, y=757):
    g = cairo.LinearGradient(0, y, 0, H); g.add_color_stop_rgba(0, *hexc(c1)); g.add_color_stop_rgba(1, *hexc(c2))
    c.rectangle(-400, y, W + 800, H); c.set_source(g); c.fill()
    c.move_to(-400, y); c.line_to(W + 400, y); stroke(c, 3)


def velho_oeste(c, t, m, cena):
    sky(c, m)
    if m is MOODS['night']: stars(c, 0.6); sun(c, 1500, 170, 55, m, True)
    else: sun(c, 1380, 520 if m is not MOODS['day'] else 180, 70, m)
    cloud(c, 200 + t*8 % 300, 170, 1.0, hexc(m['near'], 0.5)); cloud(c, 1100 + t*5 % 300, 120, 1.3, hexc(m['near'], 0.45))
    WS.mountains(c, 760, [(-100, 600), (150, 470), (330, 610), (560, 430), (760, 590), (980, 500), (1200, 610),
                          (1500, 450), (1750, 600), (2000, 520)], hexc(m['far']))
    placas = (cena.get('placas') or ['HOTEL', 'SALOON', 'BANCO', 'XERIFE'])[:4]
    for placa, (x, w, h, col) in zip(placas, ((60, 300, 300, 'a8705a'), (390, 340, 360, 'c99a6e'),
                                             (1220, 300, 310, '8e6a5e'), (1550, 330, 280, 'b5805e'))):
        WS.building(c, x, w, h, hexc(col), str(placa))
    chao(c, 'c98a5a', '8e5a3c')
    for x, y in WS.TUFTS: WS.tuft(c, x, y, hexc('6e4a2e'))


def acampamento(c, t, m, cena):
    sky(c, m)
    if m is MOODS['night']: stars(c, 0.8); sun(c, 1560, 160, 50, m, True)
    else: sun(c, 1560, 300, 60, m)
    WS.mountains(c, 760, [(-100, 640), (300, 520), (620, 650), (1000, 560), (1400, 660), (1800, 540), (2100, 640)], hexc(m['far']))
    chao(c, '3a3048', '1e1828')
    poly(c, [(1340, 820), (1500, 560), (1660, 820)]); fs(c, hexc('d8c8a0'))
    poly(c, [(1460, 820), (1500, 640), (1540, 820)]); fs(c, hexc('3a2a22'))
    glow(c, 960, 900, 90, (1, 0.6, 0.25), 0.55*(0.85 + 0.15*math.sin(t*13)), 6)


def fogueira(c, t):
    for a in (-0.4, 0.4):
        c.save(); c.translate(960, 990); c.rotate(a); rrect(c, -70, -10, 140, 20, 8); fs(c, hexc('5a3a26')); c.restore()
    for i, (col, s) in enumerate((('e8502a', 1.0), ('f6a03a', 0.7), ('ffe08a', 0.4))):
        h, w = (90 + 14*math.sin(t*11 + i))*s, 52*s
        c.move_to(960 - w, 985); c.curve_to(960 - w, 985 - h*0.6, 952, 985 - h*0.8, 960 + 4*math.sin(t*7 + i), 985 - h)
        c.curve_to(968, 985 - h*0.7, 960 + w, 985 - h*0.5, 960 + w, 985); c.close_path()
        c.set_source_rgba(*hexc(col)); c.fill()


def silhueta(c, t, m, cena):
    sky(c, m); sun(c, W*0.5, 780, 260, m)
    WS.mountains(c, 900, [(-100, 760), (260, 640), (520, 780), (900, 690), (1300, 790), (1600, 660), (2050, 760)], hexc(m['near']))
    c.rectangle(-400, 860, W + 800, H); c.set_source_rgb(0.1, 0.06, 0.11); c.fill()


def interior(c, t, m, cena):
    nome = cena['cenario']
    if nome == 'sala':
        wall(c, hexc('c9a98a') if m is not MOODS['night'] else hexc('6a5a72'), hexc('9a6a4a'))
        window(c, 1180, 170, 460, 380, m, t)
        frame_pic(c, 260, 220, 170, 130, hexc('e0b070')); frame_pic(c, 470, 260, 110, 150, hexc('8ab0c0'))
        lamp(c, 1760, 800); couch(c, 140, 820, hexc('5a7a8a')); plant(c, 1060, 800)
    elif nome == 'escritorio':
        wall(c, hexc('b9c4cc'), hexc('6a6a72'))
        window(c, 1260, 150, 520, 400, m, t); frame_pic(c, 300, 230, 220, 150, hexc('e0c060')); plant(c, 140, 800)
    else:  # jantar
        wall(c, hexc('b98a6a'), hexc('7a5236'))
        window(c, 760, 160, 400, 330, m, t)
        frame_pic(c, 260, 240, 180, 140, hexc('d0a070')); frame_pic(c, 1520, 240, 160, 180, hexc('a0c0a0'))


def fundo(c, t, cena):
    m = MOODS[CLIMAS[cena.get('clima', 'entardecer')]]
    nome = cena['cenario']
    if nome == 'cova': cova(c, t, m, cena); return
    if nome == 'palacio': palacio(c, t, m); return
    if nome in ('santuario', 'quarto_antigo'): antigo(c, t, cena); return
    if nome == 'vale': vale(c, t, m); return
    if nome in ('lago', 'praia'): lago(c, t, m, cena); return
    if LARG < ALT:
        c.set_source_rgba(*hexc({'sala': 'a58a70', 'escritorio': '949da3', 'jantar': '93705a', 'palco': '241a2a'}.get(nome, m['sky'][0]))); c.paint()
        c.translate((LARG - W)/2, 465)
    if nome == 'velho_oeste': velho_oeste(c, t, m, cena)
    elif nome == 'acampamento': acampamento(c, t, m, cena)
    elif nome == 'silhueta': silhueta(c, t, m, cena)
    elif nome in ('sala', 'escritorio', 'jantar'): interior(c, t, m, cena)
    elif nome == 'rua': street(c, m, t); ground_street(c); streetlamp(c, 220, m is not MOODS['day']); streetlamp(c, 1640, m is not MOODS['day'])
    elif nome == 'palco': stage(c, t)
    elif nome == 'telhado':
        sky(c, m); sun(c, W*0.55, 700, 200, m); stars(c, 0.25); skyline(c, 860, m, t, True)
        c.rectangle(-400, 860, W + 800, H); c.set_source_rgb(0.1, 0.06, 0.11); c.fill()
    else: plain(c, '3a2a4a', '140c18')


def frente(c, t, lt, cena):
    if cena['cenario'] == 'acampamento': fogueira(c, t)
    if cena['cenario'] == 'jantar':
        rrect(c, 260, 820, 1400, 40, 10); fs(c, hexc('9a6a44'))
        rrect(c, 290, 860, 1340, 240, 0); fs(c, hexc('7a4e30'))
    for b in cena.get('barcos') or []:
        if not b.get('atras'): barco(c, t, b)
    if cena.get('rede'): rede(c, t, lt, cena['rede'])
    for i in range(int(cena.get('cavaleiros', 0))):
        c.save(); c.translate(300 + lt*110 - i*330, 870 + (465 if LARG < ALT else 0)); WS.horse_rider(c, t + i*0.37); c.restore()


def lago(c, t, m, cena):
    """Desenhado direto na tela, serve para 16x9 e 9x16."""
    hz = ALT*0.50
    g = cairo.LinearGradient(0, 0, 0, hz)
    for pos, cor in zip((0, 0.6, 1), m['sky']): g.add_color_stop_rgba(pos, *hexc(cor))
    c.set_source(g); c.paint()
    if m is MOODS['night']: stars(c, 0.8); sun(c, LARG*0.78, ALT*0.14, 55, m, True)
    else: sun(c, LARG*0.72, hz - 130, 75, m)
    for cor, alt, fase in ((m['far'], 150, 0.0), (m['near'], 80, 2.1)):
        c.move_to(-200, hz)
        for i in range(-2, 23): c.line_to(i*LARG/20, hz - alt*(0.65 + 0.35*math.sin(i*0.9 + fase)))
        c.line_to(LARG + 200, hz); c.close_path(); c.set_source_rgba(*hexc(cor)); c.fill()
    g = cairo.LinearGradient(0, hz, 0, ALT)
    noite = m is MOODS['night']
    g.add_color_stop_rgba(0, *hexc('2b3d6e' if noite else '5c9bb5')); g.add_color_stop_rgba(1, *hexc('0e1733' if noite else '1d4a68'))
    c.rectangle(-300, hz, LARG + 600, ALT); c.set_source(g); c.fill()
    for i in range(16):
        y = hz + 14 + i*i*3.6
        for j in range(-1, int(LARG/260) + 2):
            x = j*260 + (i*97) % 260 + math.sin(t*1.3 + i + j)*24
            c.move_to(x, y); c.curve_to(x + 30, y - 9, x + 60, y - 9, x + 90, y); stroke(c, 3, (0.75, 0.88, 0.95))
    if cena['cenario'] == 'praia':
        y = ALT*0.68
        c.move_to(-300, y + 30); c.curve_to(LARG*0.3, y - 40, LARG*0.7, y + 60, LARG + 300, y)
        c.line_to(LARG + 300, ALT + 300); c.line_to(-300, ALT + 300); c.close_path(); fs(c, hexc('d3ad76'))


def peixe(c, x, y, s, ang):
    c.save(); c.translate(x, y); c.rotate(ang); c.scale(s, s)
    poly(c, [(-24, 0), (-48, -17), (-48, 17)]); fs(c, hexc('8fb4c6'), 2.6)
    c.save(); c.scale(1.9, 1); c.arc(0, 0, 17, 0, 6.3); c.restore(); fs(c, hexc('b9d6e2'), 2.6)
    c.arc(18, -4, 3.5, 0, 6.3); c.set_source_rgb(*LINE); c.fill(); c.restore()


def barco(c, t, b):
    c.save(); c.translate(b['x'], b['y'] + math.sin(t*1.6 + b['x'])*5); s = b.get('escala', 1.0); c.scale(s, s)
    casco = lambda: (c.move_to(-480, -140), c.curve_to(-250, -100, 250, -100, 480, -140), c.curve_to(440, 20, 340, 80, 250, 88),
                     c.line_to(-250, 88), c.curve_to(-340, 80, -440, 20, -480, -140), c.close_path())
    shade(c, casco, lambda: c.rectangle(-500, 10, 1000, 100), hexc('9a6236'), hexc('754726'), 4)
    for y in (-55, -5, 40): c.move_to(-420 + (y + 55), y); c.curve_to(-200, y + 18, 200, y + 18, 420 - (y + 55), y); stroke(c, 3)
    c.restore()


def rede(c, t, lt, r):
    x, y, n = r['x'], r['y'], int(r.get('peixes', 0))
    cheio = ease(lt/1.8)
    raio = 90 + min(n, 40)*3.5*cheio
    saco = lambda: (c.move_to(x - raio, y), c.curve_to(x - raio, y + raio*1.3, x + raio, y + raio*1.3, x + raio, y), c.close_path())
    saco(); c.set_source_rgba(0.1, 0.2, 0.3, 0.35); c.fill()
    c.save(); saco(); c.clip()
    for i in range(int(n*cheio)):
        px = x + math.sin(i*2.4)*raio*0.75; py = y + 24 + (i*37) % int(raio*0.85)
        peixe(c, px, py, 0.85, math.sin(t*6 + i)*0.35 + (math.pi if i % 2 else 0))
    for k in range(-12, 13):
        c.move_to(x + k*36 - 200, y); c.line_to(x + k*36 + 200, y + 400)
        c.move_to(x + k*36 + 200, y); c.line_to(x + k*36 - 200, y + 400)
    stroke(c, 2.4, (0.87, 0.78, 0.56)); c.restore()
    saco(); stroke(c, 6, (0.55, 0.42, 0.25))
    for i in range(min(n//6, 6)):   # peixes pulando
        fase = (t*0.9 + i*0.29) % 1
        peixe(c, x + (i - 2.5)*85 + fase*50, y - math.sin(fase*math.pi)*170, 0.9, -1.1 + fase*2.2)


def vale(c, t, m):
    hz = ALT*0.62
    g = cairo.LinearGradient(0, 0, 0, hz)
    for pos, cor in zip((0, 0.6, 1), m['sky']): g.add_color_stop_rgba(pos, *hexc(cor))
    c.set_source(g); c.paint()
    sun(c, LARG*0.5, ALT*0.2, 70, m, m is MOODS['night'])
    for cor, base, alt, fase in ((m['far'], hz, 320, 0.0), (m['near'], hz + 60, 190, 2.0)):
        c.move_to(-300, base + 200)
        for i in range(-3, 16): c.line_to(i*LARG/12, base - alt*(0.6 + 0.4*math.sin(i*1.1 + fase)))
        c.line_to(LARG + 300, base + 200); c.close_path(); c.set_source_rgba(*hexc(cor)); c.fill()
    chao(c, 'd09a66', '8a5a3a', ALT*0.69)
    for i in range(60):
        c.save(); c.translate((i*197) % LARG, ALT*0.71 + (i*89) % int(ALT*0.28)); c.scale(1.6, 1)
        c.arc(0, 0, 4 + i % 5, 0, 6.3); fs(c, hexc('a8795a'), 2); c.restore()


def lamparina(c, t, x, y, s=1.0, luz=True):
    if luz: glow(c, x, y - 30*s, 190*s, (1, 0.7, 0.3), 0.42 + 0.05*math.sin(t*9 + x), 6)
    c.save(); c.translate(x, y); c.scale(s, s)
    c.move_to(-34, 0); c.curve_to(-30, 30, 30, 30, 34, 0); c.close_path(); fs(c, hexc('b5703f'), 3)
    h = 44 + 6*math.sin(t*12 + x)
    c.move_to(-12, -2); c.curve_to(-14, -h*0.6, -2, -h*0.7, 0, -h); c.curve_to(6, -h*0.6, 16, -h*0.4, 12, -2)
    c.close_path(); c.set_source_rgba(*hexc('ffc44a')); c.fill(); c.restore()


def antigo(c, t, cena):
    """Ambiente do Antigo Testamento: pedra, cortinas e lamparinas."""
    fy = ALT*0.72
    c.set_source_rgba(*hexc('5a463c')); c.paint()
    for lin in range(int(fy//95) + 1):
        for col in range(-1, int(LARG//190) + 2):
            rrect(c, col*190 + (lin % 2)*95 + 5, lin*95 + 5, 180, 85, 14)
            c.set_source_rgba(*hexc(('6e574a', '766052', '685246')[(lin*3 + col) % 3])); c.fill()
    chao(c, '8a6648', '4a3428', fy)
    if cena['cenario'] == 'santuario':
        for x0, w in ((0, LARG*0.2), (LARG*0.8, LARG*0.2)):
            c.rectangle(x0, 0, w, fy); fs(c, hexc('4a2f66'), 4)
            for k in range(1, 4):
                c.move_to(x0 + w*k/4, 0); c.curve_to(x0 + w*k/4 - 18, fy*0.3, x0 + w*k/4 + 18, fy*0.6, x0 + w*k/4, fy); stroke(c, 5, (0.18, 0.1, 0.27))
            c.rectangle(x0, fy*0.12, w, 26); fs(c, hexc('c9a23a'), 3)
        cx = LARG/2
        rrect(c, cx - 8, fy - 430, 16, 430, 4); fs(c, hexc('c9a23a'), 3)
        for r in (70, 140, 210):
            c.new_sub_path(); c.arc(cx, fy - 430, r, 0, math.pi); stroke(c, 16, (0.79, 0.64, 0.23))
        glow(c, cx, fy - 450, 300, (1, 0.7, 0.3), 0.22, 6)
        for k in range(-3, 4): lamparina(c, t, cx + k*70, fy - 440, 0.6, False)
    else:
        rrect(c, LARG*0.62, ALT*0.2, 230, 290, 110); fs(c, hexc('141c3a'), 8)
        for i in range(12):
            c.arc(LARG*0.62 + 30 + (i*67) % 175, ALT*0.2 + 40 + (i*43) % 220, 3, 0, 6.3); c.set_source_rgb(1, 1, 0.9); c.fill()
        rrect(c, 90, ALT*0.39, 250, 22, 6); fs(c, hexc('5a3a26'), 3)
        lamparina(c, t, 215, ALT*0.39 - 30)
    for x, s in ((80, 1.0), (LARG - 90, 0.8)):
        c.save(); c.translate(x, fy + 70); c.scale(s, s)
        c.move_to(-35, -150); c.curve_to(-20, -110, -90, -90, -70, -20); c.curve_to(-55, 20, 55, 20, 70, -20)
        c.curve_to(90, -90, 20, -110, 35, -150); c.close_path(); fs(c, hexc('a8643c'), 4); c.restore()


def chamado(c, t, lt, dur, d):
    t0 = tempo(d.get('em', 0.3), dur)
    if lt < t0: return
    a = clamp((lt - t0)/0.5); x, y = d['x'], d['y']
    glow(c, x, y, 420, (1, 0.93, 0.65), 0.2*a, 8)
    for i in range(3):
        k = ((lt - t0)*0.6 + i/3) % 1
        c.new_sub_path(); c.arc(x, y, 50 + k*330, 0, 6.3); c.set_source_rgba(1, 0.92, 0.6, a*(1 - k)*0.8); c.set_line_width(8); c.stroke()


def cova(c, t, m, cena):
    c.set_source_rgba(*hexc('2a2030')); c.paint()
    cx, cy = LARG/2, ALT*0.14
    c.new_sub_path(); c.arc(cx, cy, 220, 0, 6.3); c.set_source_rgba(*hexc(m['sky'][1])); c.fill()
    if cena.get('tampa'):
        c.new_sub_path(); c.arc(cx + 45, cy, 215, 0, 6.3); fs(c, hexc('6a6268'), 8)
    for i in range(70):
        x, y = (i*263) % LARG, (i*151) % int(ALT*0.72)
        if math.hypot(x - cx, y - cy) < 300: continue
        c.new_sub_path(); c.arc(x, y, 45 + (i*17) % 55, 0, 6.3); fs(c, hexc(('43354a', '3a2e42', '4c3d50')[i % 3]), 3)
    glow(c, cx, cy + 250, 420, (0.75, 0.8, 1), 0.16, 6)
    chao(c, '6a5048', '2e2228', ALT*0.72)


def palacio(c, t, m):
    fy = ALT*0.72
    c.set_source_rgba(*hexc('b08a5a')); c.paint()
    rrect(c, LARG*0.3, ALT*0.17, LARG*0.4, fy - ALT*0.17, LARG*0.2); fs(c, hexc(m['sky'][1]), 8)
    for x in (LARG*0.05, LARG*0.2, LARG*0.74, LARG*0.89):
        c.rectangle(x, ALT*0.12, 65, fy - ALT*0.12); fs(c, hexc('d8c096'), 4)
        rrect(c, x - 20, ALT*0.12 - 30, 105, 40, 8); fs(c, hexc('c9a23a'), 4)
    c.rectangle(0, ALT*0.05, LARG, 60); fs(c, hexc('2f5a8a'), 4)
    chao(c, '7a4a3a', '3a2222', fy)
    poly(c, [(LARG*0.38, fy), (LARG*0.62, fy), (LARG*0.8, ALT), (LARG*0.2, ALT)]); fs(c, hexc('8a2f3a'), 4)


def leao(c, t, d, i):
    estado = d.get('estado', 'calmo')
    c.save(); c.translate(d['x'], d['y']); s = d.get('escala', 1.0); c.scale(-s if d.get('virado') else s, s)
    oval = lambda x, y, rx, ry, cor: (c.save(), c.translate(x, y), c.scale(rx, ry), c.new_sub_path(), c.arc(0, 0, 1, 0, 6.3), c.restore(), fs(c, hexc(cor), 4))
    baixo = 70 if estado == 'dormindo' else 0
    abana = math.sin(t*(5 if estado == 'rugindo' else 1.5) + i)*30
    c.move_to(110, -40); c.curve_to(230, -30, 200, -150, 190 + abana, -180); stroke(c, 18, (0.72, 0.5, 0.22))
    oval(190 + abana, -185, 24, 30, '7a3f1c')
    oval(0, -80 + baixo*0.4, 130, 110 - baixo*0.6, 'd99c48')
    for px in (-75, 75): oval(px, -8, 46, 26, 'e0a752')
    tremor = math.sin(t*40)*4 if estado == 'rugindo' else math.sin(t*1.8 + i)*3
    c.translate(tremor, -185 + baixo)
    for k in range(14):
        a = k*math.pi/7
        oval(math.cos(a)*88, math.sin(a)*88, 38, 38, '8a4a20')
    oval(0, 0, 100, 100, '8a4a20')
    for px in (-58, 58): oval(px, -66, 25, 25, 'd99c48')
    oval(0, 4, 74, 78, 'e8b260')
    for px in (-28, 28):
        if estado == 'rugindo':
            oval(px, -18, 10, 11, '2a1a10')
            c.move_to(px*1.8, -48); c.line_to(px*0.4, -32); stroke(c, 7)
        else:
            c.move_to(px - 12, -18); c.curve_to(px - 5, -9, px + 5, -9, px + 12, -18); stroke(c, 5)
    oval(0, 38, 42, 30, 'f4dcae')
    poly(c, [(-16, 16), (16, 16), (0, 34)]); fs(c, hexc('5a2a20'), 3)
    if estado == 'rugindo':
        oval(0, 66, 34, 34, '5a1a1a')
        for px in (-18, 18): poly(c, [(px - 7, 40), (px + 7, 40), (px, 60)]); fs(c, (1, 1, 1, 1), 2)
    else:
        c.move_to(-20, 46); c.curve_to(-10, 56, 0, 50, 0, 34); c.curve_to(0, 50, 10, 56, 20, 46); stroke(c, 4)
    c.restore()


def criacao(c, t, lt, dur, cena):
    """O mundo se forma: dias anteriores prontos, o dia atual surge a partir de "surge"."""
    dia = int(cena.get('dia', 0)); t0 = tempo(cena.get('surge', '20%'), dur)
    k = lambda d: 1.0 if dia > d else (ease((lt - t0)/2.0) if dia == d else 0.0)
    hz = ALT*0.52
    mix = lambda a, b, f: tuple(lerp(x, y, f) for x, y in zip(hexc(a)[:3], hexc(b)[:3]))
    def faixa(y0, y1, a, b):
        g = cairo.LinearGradient(0, y0, 0, y1); g.add_color_stop_rgba(0, *a, 1); g.add_color_stop_rgba(1, *b, 1)
        c.rectangle(-300, y0, LARG + 600, y1 - y0); c.set_source(g); c.fill()
    luz, ceu = k(1), k(2)
    topo = mix('020208', '6a6478', luz); baixo = mix('05050f', 'd8c9a8', luz)
    faixa(-300, hz, mix('020208', '3f7fc4', ceu) if ceu else topo, mix('d8c9a8', 'cfe9f7', ceu) if ceu else baixo)
    faixa(hz, ALT + 300, mix('0a1030', '3f86a8', luz), mix('03040c', '14405e', luz))
    if dia == 1:   # luz separada das trevas
        c.rectangle(LARG/2, -300, LARG, ALT + 600); c.set_source_rgba(0.01, 0.01, 0.04, 0.92*k(1)); c.fill()
        glow(c, LARG*0.25, ALT*0.3, 520, (1, 0.93, 0.7), 0.7*k(1), 8)
    for i in range(22):   # ondas
        y = hz + 16 + i*i*2.1
        for j in range(-1, int(LARG/260) + 2):
            x = j*260 + (i*97) % 260 + math.sin(t*1.3 + i + j)*24
            c.move_to(x, y); c.curve_to(x + 30, y - 9, x + 60, y - 9, x + 90, y); stroke(c, 3, mix('1a2448', 'bfe0ee', luz))
    if ceu:
        for i, (x, y) in enumerate(((180, 330), (760, 230), (520, 620), (940, 700))):
            cloud(c, x + math.sin(t*0.3 + i)*40 + (1 - ceu)*(900 if i % 2 else -900), y, 1.3, (1, 1, 1, 0.9))
    s = k(4)
    if s:
        glow(c, LARG*0.74, ALT*0.17, 260, (1, 0.85, 0.4), 0.5*s, 7)
        c.new_sub_path(); c.arc(LARG*0.74, ALT*0.17, 95*back_out(s), 0, 6.3); fs(c, hexc('ffe27a'), 4)
        c.new_sub_path(); c.arc(LARG*0.2, ALT*0.12, 52*s, 0, 6.3); fs(c, hexc('f2f1e6'), 3)
        for i in range(30):
            c.new_sub_path(); c.arc((i*211) % 500, (i*97) % 520, (3 + i % 3)*s, 0, 6.3)
            c.set_source_rgba(1, 1, 0.9, s*(0.6 + 0.4*math.sin(t*3 + i))); c.fill()
    terra = k(3)
    if terra:
        c.save(); c.translate(0, (1 - terra)*900)
        c.move_to(-300, ALT*0.70); c.curve_to(LARG*0.2, ALT*0.60, LARG*0.45, ALT*0.76, LARG*0.65, ALT*0.71)
        c.curve_to(LARG*0.82, ALT*0.66, LARG*0.95, ALT*0.62, LARG + 300, ALT*0.65)
        c.line_to(LARG + 300, ALT + 1200); c.line_to(-300, ALT + 1200); c.close_path(); fs(c, hexc('6faa4c'), 4)
        for x, y, e in ((110, 1290, 1.2), (960, 1250, 1.35), (850, 1400, 0.8)):
            g = back_out(clamp((terra - 0.3)/0.7))
            c.save(); c.translate(x, y); c.scale(e*S(g), e*S(g))
            rrect(c, -18, -150, 36, 160, 10); fs(c, hexc('7a5232'), 4)
            for px, py, r in ((-55, -170, 65), (55, -170, 65), (0, -235, 80)):
                c.new_sub_path(); c.arc(px, py, r, 0, 6.3); fs(c, hexc('3f8a3a'), 4)
            c.restore()
        for i in range(34):
            x, y = (i*173) % LARG, ALT*0.74 + (i*89) % int(ALT*0.24)
            c.new_sub_path(); c.arc(x, y, 9*terra, 0, 6.3); fs(c, hexc(('f26a6a', 'f7d154', 'ffffff')[i % 3]), 2)
        c.restore()
    v = k(5)
    if v:
        for i in range(7):   # aves
            x = (i*190 + t*90) % (LARG + 200) - 100 - (1 - v)*LARG; y = 480 + (i % 3)*90 + math.sin(t*2 + i)*20
            a = math.sin(t*9 + i)*18
            c.move_to(x - 34, y - a); c.curve_to(x - 18, y - 18, x - 6, y - 10, x, y); c.curve_to(x + 6, y - 10, x + 18, y - 18, x + 34, y - a); stroke(c, 7)
        for i in range(4):   # peixes pulando
            f = (t*0.6 + i*0.27) % 1
            peixe(c, 170 + i*230 + f*70, hz + 170 - math.sin(f*math.pi)*150, 1.3*v, -1.1 + f*2.2)
    a = k(6)
    if a:
        g = S(back_out(a))
        leao(c, t, {'x': 200, 'y': 1610, 'escala': 0.9*g}, 0)
        for x, y in ((870, 1600), (720, 1720)):   # ovelhas
            c.save(); c.translate(x, y); c.scale(g, g)
            for px in (-40, 30): rrect(c, px, -30, 14, 50, 6); fs(c, hexc('3a2a24'), 3)
            for px, py in ((-45, -55), (0, -75), (45, -55), (0, -45)):
                c.new_sub_path(); c.arc(px, py, 45, 0, 6.3); fs(c, hexc('f4efe4'), 3)
            c.new_sub_path(); c.arc(-75, -80, 30, 0, 6.3); fs(c, hexc('3a2a24'), 3)
            c.restore()
        for x, h in ((470, 1.0), (620, 0.93)):   # homem e mulher em silhueta
            c.save(); c.translate(x, 1540); c.scale(g*h, g*h)
            glow(c, 0, -170, 230, (1, 0.92, 0.6), 0.07*a, 6)
            c.new_sub_path(); c.arc(0, -300, 42, 0, 6.3); c.set_source_rgba(*hexc('3a2433')); c.fill()
            poly(c, [(-55, -250), (55, -250), (38, -120), (30, 0), (8, 0), (0, -100), (-8, 0), (-30, 0), (-38, -120)])
            c.set_source_rgba(*hexc('3a2433')); c.fill(); c.restore()
    d = k(7)
    if d:
        glow(c, LARG/2, ALT*0.3, 800, (1, 0.8, 0.4), 0.09*d, 9)


def bicho(c, tipo, x, y, s, passo=0.0):
    c.save(); c.translate(x, y - abs(math.sin(passo))*10); c.scale(s, s)
    def oval(px, py, rx, ry, cor):
        c.save(); c.translate(px, py); c.scale(rx, ry); c.new_sub_path(); c.arc(0, 0, 1, 0, 6.3); c.restore(); fs(c, hexc(cor), 4)
    if tipo == 'girafa':
        for px in (-35, -10, 15, 38): rrect(c, px, -100, 14, 100, 5); fs(c, hexc('d9a441'), 3)
        poly(c, [(25, -140), (62, -290), (90, -285), (60, -120)]); fs(c, hexc('e6b450'), 4)
        oval(0, -125, 65, 42, 'e6b450'); oval(90, -295, 34, 22, 'e6b450')
        for px, py in ((-30, -130), (5, -110), (25, -140), (55, -200), (68, -250)): oval(px, py, 11, 11, '8a5a24')
        oval(98, -302, 4, 4, '2a1a10')
    elif tipo == 'elefante':
        for px in (-70, -30, 15, 50): rrect(c, px, -75, 32, 78, 10); fs(c, hexc('8f98a8'), 4)
        oval(-5, -110, 95, 70, '9aa3b3'); oval(85, -145, 52, 52, '9aa3b3'); oval(62, -145, 28, 44, '8f98a8')
        c.move_to(128, -140); c.curve_to(170, -110, 140, -50, 165, -40); stroke(c, 24, (0.6, 0.64, 0.7))
        oval(103, -158, 6, 6, '2a1a10')
    else:  # ovelha
        for px in (-40, 25): rrect(c, px, -35, 14, 40, 5); fs(c, hexc('3a2a24'), 3)
        for px, py in ((-40, -55), (0, -72), (40, -55), (0, -45)): oval(px, py, 42, 42, 'f4efe4')
        oval(68, -78, 28, 26, '3a2a24')
    c.restore()


def arca(c, t, lt, dur, cena):
    """Fases: 1 aviso, 2 construção, 3 animais, 4 chuva, 5 flutuando, 6 bonança, 7 pomba, 8 monte, 9 arco-íris."""
    f = int(cena.get('fase', 1)); p = ease((lt - tempo(cena.get('surge', '10%'), dur))/max(1.0, dur*0.6))
    chuva = f in (4, 5); noite = chuva
    g = cairo.LinearGradient(0, 0, 0, ALT*0.7)
    a, b = (('2a3348', '66708a') if noite else (('6a9ac8', 'cfe6f2') if f != 1 else ('7a5a6a', 'e8b080')))
    g.add_color_stop_rgba(0, *hexc(a)); g.add_color_stop_rgba(1, *hexc(b)); c.set_source(g); c.paint()
    if f >= 6:
        c.new_sub_path(); c.arc(LARG*0.8, ALT*0.14, 80, 0, 6.3); fs(c, hexc('ffe27a'), 4)
    if f == 9:
        for i, cor in enumerate(('e8483a', 'f59a3a', 'f7d948', '5ab85a', '4aa0e0', '4a5ac0', '8a55b0')):
            c.new_sub_path(); c.arc(LARG/2, ALT*0.62, 660 - i*34, math.pi, math.pi*(1 + p)); stroke(c, 34, hexc(cor)[:3])
    for i, (x, y) in enumerate(((180, 250), (620, 180), (960, 360), (330, 430))):
        if f < 6 or i < 2:
            cor = (0.28, 0.3, 0.38, 1) if chuva else (1, 1, 1, 0.9)
            cloud(c, x + math.sin(t*0.3 + i)*40, y, 2.0 if chuva else 1.2, cor)
    agua = {5: 1.0, 6: 1.0, 7: 0.9, 4: 0.35*p}.get(f, 0)
    nivel = lerp(ALT + 100, ALT*0.66, agua)
    if f <= 4: chao(c, '8fae58' if f < 4 else '6a7a50', '5a6a34', ALT*0.70)
    if f >= 8:
        poly(c, [(-300, ALT + 200), (-100, ALT*0.82), (LARG*0.3, ALT*0.68), (LARG*0.7, ALT*0.68), (LARG + 100, ALT*0.82), (LARG + 300, ALT + 200)])
        fs(c, hexc('7a6a58'), 5); chao(c, '86a854', '4f6a30', ALT*0.82)
    # arca
    if f >= 2:
        sobe = p if f == 2 else 1.0
        base = {5: ALT*0.70, 6: ALT*0.70, 7: ALT*0.69, 4: lerp(ALT*0.72, ALT*0.70, p)}.get(f, ALT*0.72 if f < 8 else ALT*0.69)
        bal = math.sin(t*1.7)*14 if f in (5, 6, 7) else 0
        c.save(); c.translate(LARG/2, base + bal); c.rotate(math.sin(t*1.2)*0.035 if f == 5 else 0)
        if f == 2:
            c.rectangle(-520, -700*sobe, 1040, 700*sobe + 40); c.clip()
        casco = lambda: (c.move_to(-470, -250), c.line_to(470, -250), c.curve_to(440, -60, 360, 10, 290, 20),
                         c.line_to(-290, 20), c.curve_to(-360, 10, -440, -60, -470, -250), c.close_path())
        shade(c, casco, lambda: c.rectangle(-500, -90, 1000, 130), hexc('9a6236'), hexc('754726'), 5)
        c.save(); casco(); c.clip()
        for y in (-200, -145, -90, -35): c.move_to(-480, y); c.line_to(480, y); stroke(c, 3)
        c.restore()
        rrect(c, -290, -430, 580, 180, 8); fs(c, hexc('b07a48'), 5)
        poly(c, [(-330, -430), (0, -550), (330, -430)]); fs(c, hexc('6a4028'), 5)
        for x in (-220, -130, 100, 190): rrect(c, x, -385, 55, 60, 8); fs(c, hexc('3a2418'), 4)
        rrect(c, -55, -390, 110, 140, 40); fs(c, hexc('3a2418'), 4)
        c.restore()
        if f == 2:
            for x in (-430, 430):
                rrect(c, LARG/2 + x - 9, base - 520, 18, 540, 4); fs(c, hexc('c9a070'), 3)
    if f == 3:
        for i, tipo in enumerate(('girafa', 'girafa', 'elefante', 'elefante', 'ovelha', 'ovelha')):
            k = clamp(p*1.5 - (i//2)*0.25)
            bicho(c, tipo, lerp(-250 - i*40, 400 + (i % 2)*230 - (i//2)*40, k), ALT*0.79 + (i//2)*120, 0.85, t*8 + i if k < 1 else 0)
    if f >= 9:
        for i, (tipo, x, y) in enumerate((('girafa', 150, 1720), ('elefante', 860, 1730), ('ovelha', 420, 1800))):
            bicho(c, tipo, x, y, 0.8)
    if agua:
        c.move_to(-300, nivel)
        for i in range(-3, 30):
            x = i*LARG/20; c.line_to(x, nivel + math.sin(t*2.4 + i*0.9)*14)
        c.line_to(LARG + 400, ALT + 300); c.line_to(-300, ALT + 300); c.close_path()
        c.set_source_rgba(0.13, 0.32, 0.48, 0.94); c.fill()
        for i in range(12):
            y = nivel + 60 + i*i*4
            for j in range(-1, 5):
                x = j*290 + (i*97) % 290 + math.sin(t + i + j)*30
                c.move_to(x, y); c.curve_to(x + 30, y - 10, x + 60, y - 10, x + 90, y); stroke(c, 3, (0.7, 0.85, 0.95))
    if f == 7:   # pomba
        x = lerp(LARG + 120, LARG*0.3, p); y = 520 + math.sin(t*3)*25; a = math.sin(t*12)*35
        glow(c, x, y, 150, (1, 1, 0.9), 0.08, 5)
        poly(c, [(x - 10, y), (x + 30, y - 75 - a), (x + 45, y)]); fs(c, (0.96, 0.96, 0.96, 1), 3)
        for dx, dy, rx, ry in ((10, 8, 58, 28), (-48, -10, 24, 22)):
            c.save(); c.translate(x + dx, y + dy); c.scale(rx, ry); c.new_sub_path(); c.arc(0, 0, 1, 0, 6.3); c.restore(); fs(c, (1, 1, 1, 1), 3)
        c.new_sub_path(); c.arc(x - 55, y - 15, 4, 0, 6.3); c.set_source_rgb(*LINE); c.fill()
        c.move_to(x - 70, y - 6); c.line_to(x - 118, y + 14); stroke(c, 4, (0.3, 0.4, 0.15))
        for i in range(3): poly(c, [(x - 82 - i*14, y + i*5), (x - 100 - i*14, y - 8 + i*5), (x - 92 - i*14, y + 12 + i*5)]); fs(c, hexc('5a9a3a'), 2)
    if chuva:
        for i in range(190):
            x = (i*137 - t*260) % (LARG + 200) - 100; y = (i*311 + t*1500) % ALT
            c.move_to(x, y); c.line_to(x - 9, y + 48)
        c.set_source_rgba(0.8, 0.88, 1, 0.55*(p if f == 4 else 1)); c.set_line_width(3); c.stroke()


def babel(c, t, lt, dur, cena):
    """fase = andares no começo da cena; sobe um pouco durante ela. fase 0 = sem torre."""
    fase = int(cena.get('fase', 0)); hz = ALT*0.70
    g = cairo.LinearGradient(0, 0, 0, hz)
    g.add_color_stop_rgba(0, *hexc('5a86c0')); g.add_color_stop_rgba(1, *hexc('f2d6a8')); c.set_source(g); c.paint()
    for i, (x, y) in enumerate(((160, 300), (880, 200), (700, 620))):
        cloud(c, x + math.sin(t*0.3 + i)*40, y, 1.2, (1, 1, 1, 0.85))
    for i in range(9):   # casas ao longe
        x = i*135 - 30; h = 80 + (i*53) % 90
        rrect(c, x, hz - h, 115, h + 5, 6); fs(c, hexc(('c99a6e', 'b5805e', 'd8b080')[i % 3]), 3)
        rrect(c, x + 42, hz - 45, 30, 48, 12); fs(c, hexc('5a3a26'), 3)
    if fase:
        n = fase + (ease(lt/dur) if cena.get('surge') else 0)
        for i in range(int(math.ceil(n))):
            k = min(1.0, n - i); w = 720 - i*65; h = 130*k; y = hz + 20 - i*130
            poly(c, [(LARG/2 - w/2, y), (LARG/2 - w/2 + 22, y - h), (LARG/2 + w/2 - 22, y - h), (LARG/2 + w/2, y)])
            fs(c, hexc('c07a4a' if i % 2 else 'b06a40'), 5)
            if k > 0.8:
                for j in range(max(1, int(w//120))):
                    x = LARG/2 - w/2 + 60 + j*120
                    rrect(c, x, y - 90, 42, 90, 21); fs(c, hexc('4a2a1c'), 3)
    chao(c, 'd0a066', '8a603a', hz)


def adereco(c, t, p):
    """Desenhado nas coordenadas do personagem (pés em 0,0)."""
    if p.get('coroa'):
        poly(c, [(-52, -505), (-56, -585), (-28, -545), (0, -598), (28, -545), (56, -585), (52, -505)]); fs(c, hexc('f2c43a'), 3)
    if p.get('capacete'):
        c.move_to(-58, -492); c.curve_to(-58, -570, 58, -570, 58, -492); c.close_path(); fs(c, hexc('b98a3a'), 3)
        rrect(c, -64, -498, 128, 14, 6); fs(c, hexc('d6a94c'), 3)
        c.move_to(-6, -548); c.curve_to(-20, -610, 40, -610, 50, -560); c.curve_to(30, -575, 10, -570, -6, -548)
        c.close_path(); fs(c, hexc('a8362e'), 3)
    if p.get('lanca'):
        x = -150 if p.get('virado') else 150
        rrect(c, x - 6, -600, 12, 600, 4); fs(c, hexc('7a5232'), 3)
        poly(c, [(x, -690), (x - 22, -610), (x, -592), (x + 22, -610)]); fs(c, hexc('b8c0c8'), 3)
    if p.get('funda'):
        ang = t*14; hx, hy = 30, -380
        px, py = hx + 95*math.cos(ang), hy + 40*math.sin(ang)
        c.move_to(hx, hy); c.line_to(px, py); stroke(c, 5, (0.35, 0.22, 0.12))
        c.arc(px, py, 14, 0, 6.3); fs(c, hexc('8a8a92'), 3)


def pedra(c, lt, dur, d):
    t0, t1 = tempo(d['em'], dur), tempo(d['ate'], dur)
    if not t0 <= lt <= t1: return
    k = (lt - t0)/(t1 - t0)
    for i, a in ((3, 0.15), (2, 0.3), (1, 0.55), (0, 1.0)):
        q = max(0, k - i*0.05)
        c.arc(lerp(d['de'][0], d['para'][0], q), lerp(d['de'][1], d['para'][1], q) - math.sin(q*math.pi)*90, 22, 0, 6.3)
        c.set_source_rgba(0.55, 0.55, 0.6, a); c.fill()


# ------------------------------------------------------------------ personagens e elementos
def pe(): return 1500 if LARG < ALT else 1035
def escala_padrao(): return 1.6 if LARG < ALT else 1.25


def altura_cabeca(p):
    s = p.get('escala', escala_padrao())
    return p.get('y', pe()) - (250 if CAST[p['quem']].get('chibi') else 470)*s


def desenhar_personagem(c, p, t, lt, dur, i, falas):
    x, y = p['x'], p.get('y', pe())
    if 'andar' in p:
        a = p['andar']; t0, t1 = tempo(a['em'], dur), tempo(a['ate'], dur)
        k = clamp((lt - t0)/(t1 - t0)); x = lerp(x, a['para'], ease(k))
        if 0 < k < 1: y -= abs(math.sin(lt*11))*14
    c.save(); c.translate(x, y); s = p.get('escala', escala_padrao())
    dorme = p.get('deitado', False)
    if dorme:
        rrect(c, -360*s, -20*s, 400*s, 45*s, 18); fs(c, hexc('b89a62'), 3)
        c.save(); c.translate(0, -65*s); c.rotate(-math.pi/2)
    if dorme: pass
    elif 'cair' not in p:
        c.save(); c.scale(s, s*0.16); c.arc(0, 0, 110, 0, 6.3); c.set_source_rgba(0, 0, 0, 0.22); c.fill(); c.restore()
    else:
        k = clamp((lt - tempo(p['cair'], dur))/0.9)**2
        c.translate(0, -70*s*k); c.rotate((-1 if p['x'] >= LARG/2 else 1)*k*math.pi/2)
    c.scale(s, s)
    pose, destino, k = POSES_PT[p.get('pose', 'parado')], None, 0
    for quando, nova in sorted(((tempo(a, dur), b) for a, b in p.get('gestos') or [])):
        if lt >= quando:
            kk = ease((lt - quando)/0.45)
            if kk < 1: destino, k = POSES_PT[nova], kk; break
            pose = POSES_PT[nova]
    ex = EXPR_PT[p.get('expressao', 'neutro')]
    for quando, nova in sorted(((tempo(a, dur), b) for a, b in p.get('expressoes') or [])):
        if lt >= quando: ex = EXPR_PT[nova]
    janelas = [(tempo(a, dur), tempo(b, dur)) for a, b in p.get('falando') or []] + falas
    if any(a <= lt <= b for a, b in janelas) and int(lt*8) % 2 == 0:
        EXPR['_fala'] = dict(EXPR[ex], mouth_o=True); ex = '_fala'
    pisca = dorme or p.get('olhos_fechados', False) or ((t + i*1.37) % 3.6) < 0.13
    if p.get('ajoelhado'):
        c.rectangle(-400, -900, 800, 905); c.clip(); c.translate(0, 110)
    character(c, p['quem'], t, pose, ex, pisca, p.get('virado', False), destino, k, i)
    adereco(c, t, p)
    if dorme:
        c.restore()
        ini = -170 if CAST[p['quem']].get('chibi') else -330
        rrect(c, ini*s, -135*s, (20 - ini)*s, 140*s, 40); fs(c, hexc('7a4a4a'), 3)
    c.restore()


def janela(e, dur):
    t0 = tempo(e.get('em', 0.3), dur)
    t1 = tempo(e['ate'], dur) if 'ate' in e else (min(dur, t0 + 3.0) if e['tipo'] == 'balao' else dur + 1)
    return t0, t1


def estrelas(c, lt, t0, x, y, titulo, nota):
    if lt < t0: return
    font(c, 34)
    text_c(c, titulo, x, y, 34, (1, 1, 1, clamp((lt - t0)/0.25)))
    for i in range(5):
        s = back_out((lt - t0 - 0.25 - i*0.12)/0.25)
        if s <= 0: continue
        c.save(); c.translate(x - 96 + i*48, y + 46); c.scale(S(s), S(s))
        pts = [((20 if j % 2 == 0 else 9)*math.cos(-math.pi/2 + j*math.pi/5),
                (20 if j % 2 == 0 else 9)*math.sin(-math.pi/2 + j*math.pi/5)) for j in range(10)]
        poly(c, pts); fs(c, hexc('f2c43a' if i < nota else '8a8490'), 2.4); c.restore()


def caber(c, texto, tam):
    font(c, tam); larg = c.text_extents(texto).width
    return tam if larg <= LARG - 120 else tam*(LARG - 120)/larg


def desenhar_elemento(c, e, lt, dur, cena):
    tipo = e['tipo']; t0, t1 = janela(e, dur)
    ate = t1 if 'ate' in e else None
    if tipo == 'nome': tag(c, lt, t0, e['x'], e['y'], str(e['titulo']), e.get('sub'))
    elif tipo == 'carimbo': stamp(c, lt, t0, e['x'], e['y'], str(e['texto']))
    elif tipo == 'balao':
        p = next(p for p in cena['personagens'] if p.get('id', p['quem']) == e['quem'])
        hx, hy = p.get('andar', {}).get('para', p['x']), altura_cabeca(p)
        bx = clamp(e.get('x', hx + (120 if hx < LARG/2 else -120)), 310, LARG - 310)
        by = e.get('y', max(150, hy - 230))
        bubble(c, lt, t0, t1, bx, by, str(e['texto']), tip=(hx - bx, hy - by - 85), size=34, maxw=520,
               think=e.get('pensamento', False))
    elif tipo == 'legenda': caption(c, lt, t0, t1, str(e['texto']), y=e.get('y', 1650 if LARG < ALT else 960))
    elif tipo == 'titulo': bigword(c, lt, t0, e['x'], e['y'], str(e['texto']), caber(c, str(e['texto']), e.get('tamanho', 80)), (1, 0.86, 0.35), t1=ate)
    elif tipo == 'icone': icon(c, lt, t0, e['x'], e['y'], ICONES[e['icone']], e.get('tamanho', 1.0), t1=ate)
    elif tipo == 'contador': counter(c, lt, t0, dur, e['x'], e['y'], e.get('de', 0), e['para'], prefix=e.get('prefixo', 'R$ '))
    elif tipo == 'cartao': card(c, lt, t0, e['x'], e['y'], str(e['titulo']), [str(x) for x in e['linhas']], t1=ate)
    elif tipo == 'estrelas': estrelas(c, lt, t0, e['x'], e['y'], str(e['titulo']), e.get('nota', 5))


def quadro(cenas, t, total, escala):
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, int(LARG*escala), int(ALT*escala))
    c = cairo.Context(surf); c.scale(escala, escala)
    idx = next((i for i, s in enumerate(cenas) if s['t0'] <= t < s['t1']), len(cenas) - 1)
    cena = cenas[idx]; lt = t - cena['t0']; dur = cena['t1'] - cena['t0']
    za, zb = cena.get('zoom', [1.0, 1.10])
    z = lerp(za, zb, ease(lt/dur))

    def cam(prof):
        zz = 1 + (z - 1)*prof
        c.translate(LARG/2, ALT*0.62); c.scale(zz, zz); c.translate(-LARG/2 - (lt - dur/2)*3*prof, -ALT*0.62)

    c.save(); cam(0.6)
    if cena['cenario'] == 'criacao': criacao(c, t, lt, dur, cena)
    elif cena['cenario'] == 'arca': arca(c, t, lt, dur, cena)
    elif cena['cenario'] == 'babel': babel(c, t, lt, dur, cena)
    else: fundo(c, t, cena)
    c.restore()
    c.save(); cam(1.0)
    for b in cena.get('barcos') or []:
        if b.get('atras'): barco(c, t, b)
    elementos = cena.get('elementos') or []
    if cena.get('chamado'): chamado(c, t, lt, dur, cena['chamado'])
    for i, d in enumerate(cena.get('leoes') or []): leao(c, t, d, i)
    for i, p in enumerate(cena.get('personagens') or []):
        pid = p.get('id', p['quem'])
        falas = [janela(e, dur) for e in elementos if e['tipo'] == 'balao' and e['quem'] == pid and not e.get('pensamento')]
        falas = [(a, min(b, a + 1.6)) for a, b in falas]
        desenhar_personagem(c, p, t, lt, dur, i*3 + 1, falas)
    if cena.get('pedra'): pedra(c, lt, dur, cena['pedra'])
    frente(c, t, lt, cena)
    c.restore()
    cor = MOODS[CLIMAS[cena.get('clima', 'entardecer')]]['dust']
    for x, y, r, ph, sp in EN.DUST:
        c.arc((x/W*LARG + t*sp) % LARG, (y/H*ALT - t*sp*0.6) % ALT, r, 0, 6.3)
        c.set_source_rgba(*cor, 0.2 + 0.3*(0.5 + 0.5*math.sin(t*1.7 + ph))); c.fill()
    EN.W, EN.H = LARG, ALT
    vignette(c, 0.5)
    c.save(); cam(0.5)
    EN.W, EN.H = LARG, ALT
    for e in elementos: desenhar_elemento(c, e, lt, dur, cena)
    c.restore()
    EN.W, EN.H = W, H
    f = 0
    if idx > 0: f = max(f, 1 - ease(lt/0.12))
    if idx < len(cenas) - 1: f = max(f, ease((lt - (dur - 0.1))/0.1))
    f = max(f, 1 - ease(t/0.5), ease((t - (total - 0.8))/0.8))
    if f > 0: c.set_source_rgba(0, 0, 0, f); c.paint()
    return surf


# ------------------------------------------------------------------ som
rng = np.random.default_rng(1)


def som(tipo):
    def env(n, a, dec): t = np.arange(n)/SR; return np.minimum(1, t/a)*np.exp(-t*dec)
    def seno(f0, f1, dur, dec, amp):
        n = int(dur*SR); t = np.arange(n)/SR; f = (f0 - f1)*np.exp(-t*25) + f1
        return amp*np.sin(2*np.pi*np.cumsum(f)/SR)*env(n, 0.002, dec)
    def ruido(dur, suave, amp):
        n = int(dur*SR); x = np.convolve(rng.standard_normal(n), np.ones(suave)/suave, 'same')
        return amp*x/np.abs(x).max()*np.sin(np.pi*np.arange(n)/n)**2
    if tipo == 'pop': return seno(900, 300, 0.12, 30, 0.45)
    if tipo == 'thud': return seno(190, 50, 0.35, 14, 0.9)
    if tipo == 'boom': return seno(130, 40, 0.6, 6, 0.6)
    if tipo == 'ding': return seno(1500, 1500, 0.3, 14, 0.25)
    if tipo == 'coins': return np.concatenate([seno(f, f, 0.08, 40, 0.2) for f in (2600, 3300, 2900, 3800, 3100, 4000, 3500)])
    if tipo == 'whoosh': return ruido(0.5, 30, 0.35)
    if tipo == 'swish': return ruido(0.28, 3, 0.1)
    return ruido(0.25, 2, 0.18)  # paper


def mixar(cenas, vozes, total, pasta, destino):
    n = int(total*SR) + SR
    trilha = np.zeros(n, np.float32)

    def por(t, s, ganho=1.0):
        i = max(0, int(t*SR)); trilha[i:i + len(s)] += (s[:max(0, n - i)]*ganho).astype(np.float32)

    for i, cena in enumerate(cenas):
        dur = cena['t1'] - cena['t0']
        if i: por(cena['t0'] - 0.2, som('whoosh'), 0.45)
        for e in cena.get('elementos') or []:
            por(cena['t0'] + janela(e, dur)[0], som(ELEMENTOS[e['tipo']][2]), 0.45)
        if cena.get('chamado'):
            for k in range(2): por(cena['t0'] + tempo(cena['chamado'].get('em', 0.3), dur) + k*0.25, som('ding'), 0.8)
        if cena['cenario'] == 'arca' and cena.get('fase') in (4, 5):
            n_ = int(dur*SR); ch = np.diff(rng.standard_normal(n_ + 1))
            por(cena['t0'], ch*np.minimum(1, np.minimum(np.arange(n_), n_ - np.arange(n_))/(SR*0.4)), 0.035)
        for d in cena.get('leoes') or []:
            if d.get('estado') == 'rugindo':
                n_ = int(1.3*SR); tt = np.arange(n_)/SR
                ronco = np.convolve(rng.standard_normal(n_), np.ones(60)/60, 'same')*6 + np.sin(2*np.pi*75*tt)
                por(cena['t0'] + 0.3, ronco*np.sin(np.pi*tt/1.3)*(0.7 + 0.3*np.sin(2*np.pi*28*tt)), 0.3); break
        if cena.get('pedra'):
            por(cena['t0'] + tempo(cena['pedra']['em'], dur), som('whoosh'), 0.8)
            por(cena['t0'] + tempo(cena['pedra']['ate'], dur), som('thud'), 0.8)
        for p in cena.get('personagens') or []:
            if 'cair' in p: por(cena['t0'] + tempo(p['cair'], dur) + 0.9, som('boom'), 0.9)
        if vozes[i] is not None: por(cena['t0'] + 0.1, vozes[i])
    musica = next((pasta / f for f in ('musica.mp3', 'musica.wav', 'musica.m4a') if (pasta / f).exists()), None)
    if musica:
        m = ler_audio(musica)
        if len(m): 
            m = np.resize(m, n)*0.12
            m[-SR*2:] *= np.linspace(1, 0, SR*2)
            trilha += m
    with wave.open(str(destino), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(trilha, -1, 1)*32767).astype(np.int16).tobytes())


# ------------------------------------------------------------------ principal
def montar_tempos(doc, vozes):
    t = 0.0
    pausa = float(doc.get('pausa', 0.15))
    for cena, voz in zip(doc['cenas'], vozes):
        if voz is not None: fala = len(voz)/SR + 0.1 + pausa
        else: fala = len((cena.get('narracao') or '').split())/2.6 + 0.1 + pausa
        dur = max(float(cena.get('duracao', 0)), fala, 2.0)
        cena['t0'], cena['t1'] = t, t + dur
        t += dur
    return t


def contato(cenas, total, destino):
    from PIL import Image
    tw, th = LARG//3, ALT//3
    cols = min(5 if LARG < ALT else 3, len(cenas)); lin = math.ceil(len(cenas)/cols)
    folha = Image.new('RGB', (cols*tw, lin*th))
    tmp = destino.parent / '_q.png'
    for i, s in enumerate(cenas):
        quadro(cenas, s['t0'] + (s['t1'] - s['t0'])*0.7, total, 1/3).write_to_png(str(tmp))
        folha.paste(Image.open(tmp).convert('RGB'), ((i % cols)*tw, (i//cols)*th))
    tmp.unlink()
    folha.save(destino, quality=88)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('historia')
    for f in ('previa', 'contato', 'validar', 'sem-tts'): ap.add_argument('--' + f, action='store_true')
    a = ap.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', a.historia): raise Erro('nome da história: use só letras, números, - e _')
    pasta = ROOT / 'historias' / a.historia
    if not (pasta / 'cenas.yaml').exists(): raise Erro(f'não achei {pasta / "cenas.yaml"}')
    doc = yaml.safe_load((pasta / 'cenas.yaml').read_text(encoding='utf-8'))
    validar(doc)
    if a.validar: print(f'OK: {len(doc["cenas"])} cenas'); return
    saida = ROOT / 'saida' / a.historia; saida.mkdir(parents=True, exist_ok=True)
    vozes = narracoes(doc, pasta, saida, not (a.sem_tts or a.contato))
    total = montar_tempos(doc, vozes); cenas = doc['cenas']
    contato(cenas, total, saida / 'contato.jpg')
    if a.contato: print(saida / 'contato.jpg'); return
    escala, fps = (0.5, 15) if a.previa else (1.0, FPS)
    wav = saida / 'audio.wav'; mixar(cenas, vozes, total, pasta, wav)
    mp4 = saida / f'{a.historia}{"_previa" if a.previa else ""}.mp4'
    lufs = -14 if any(v is not None for v in vozes) else -22
    ff = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgra',
                           '-s', f'{int(LARG*escala)}x{int(ALT*escala)}', '-r', str(fps), '-i', '-', '-i', str(wav),
                           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p',
                           '-af', f'loudnorm=I={lufs}:TP=-1.5', '-ar', '44100', '-c:a', 'aac', '-b:a', '192k',
                           '-t', f'{total:.3f}', str(mp4)], stdin=subprocess.PIPE)
    quadros = int(total*fps)
    for i in range(quadros):
        ff.stdin.write(bytes(quadro(cenas, i/fps, total, escala).get_data()))
        if i % (fps*10) == 0: print(f'{i}/{quadros} quadros', flush=True)
    ff.stdin.close()
    if ff.wait(): raise Erro('o ffmpeg falhou')
    print(f'Pronto: {mp4} ({total:.1f}s)')


if __name__ == '__main__':
    try:
        main()
    except Erro as ex:
        sys.exit(f'ERRO: {ex}')
    except yaml.YAMLError as ex:
        sys.exit(f'ERRO de formatação no cenas.yaml:\n{ex}')
