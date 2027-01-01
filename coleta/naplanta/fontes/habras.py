"""Habras Construtora (Mogi das Cruzes, Suzano, Ferraz, Atibaia, capital): a lista /imoveis/ traz um card por
empreendimento com etapa, "Cidade - UF", nome, dormitorios e area; a pagina de cada um traz o endereco.
Os "entregue" ficam de fora: o site nao diz se ainda ha unidades a venda."""
import re
from bs4 import BeautifulSoup
from naplanta.dominio.texto import cita_mcmv
from naplanta.infra import rede

BASE = 'https://www.habrasconstrutora.com.br'
ETAPAS = {'breve lançamento': 'Breve lançamento', 'lançamento': 'Lançamento', 'em obras': 'Em obras'}
LOCAL = re.compile(r'^(.+?)\s+-\s+([A-Z]{2})$')
CAPITAL = {'Itaim Paulista', 'Campo Limpo'}  # bairros da capital que o card traz no lugar da cidade
ENDERECO = re.compile(r'Endereço do empreendimento:\s*(.+?)\s+Saiba mais')


def cards(html):
    """(url, etapa, cidade, uf, nome, dorms, m2, foto) de cada card da lista, sem repetir nem trazer os entregues."""
    vistos, fotos = {}, {}
    for a in BeautifulSoup(html, 'html.parser').find_all('a', href=re.compile(rf'^{BASE}/[a-z0-9-]+/$')):
        if img := a.find('img'):  # cada card tem dois links: o da foto e o da etapa
            fotos.setdefault(a['href'], img.get('src'))
        bloco = a.find_parent(lambda t: t.name == 'div' and ' - ' in t.get_text())  # o card e o menor bloco com "Cidade - UF"
        partes = [p.strip() for p in bloco.get_text('|', strip=True).split('|')] if bloco else []
        if len(partes) < 3 or not (local := LOCAL.match(partes[1])) or not (etapa := ETAPAS.get(partes[0].lower())):
            continue
        dorms = [int(x) for p in partes[3:] if 'dorm' in p.lower() for x in re.findall(r'\d', p)]
        m2 = [float(x.replace(',', '.')) for p in partes[3:] if 'm²' in p for x in re.findall(r'\d{2,3}(?:,\d+)?', p)]
        cidade = 'São Paulo' if local[1] in CAPITAL else local[1]
        nome = ' '.join(w.capitalize() if w.islower() else w for w in partes[2].split())
        vistos.setdefault(a['href'], (a['href'], etapa, cidade, local[2], nome,
                                      [min(dorms), max(dorms)] if dorms else None, [min(m2), max(m2)] if m2 else None))
    return [v + (fotos.get(v[0]),) for v in vistos.values()]


def parse(url, html, card):
    _, etapa, cidade, uf, nome, dorms, m2, foto = card
    s = BeautifulSoup(html, 'html.parser')
    for t in s(['script', 'style', 'svg', 'header', 'footer', 'nav']):
        t.decompose()
    texto = ' '.join(s.get_text(' ').split())
    end = ENDERECO.search(texto)
    return {
        'nome': nome,
        'construtora': 'Habras',
        'etapa': etapa,
        'endereco': end[1] if end else None,
        'cidade': cidade,
        'uf': uf,
        'lat': None, 'lng': None,
        'dorms': dorms,
        'm2': m2,
        'texto': f'{nome} apartamentos',
        'imagem': foto,  # a do card: o og:image de algumas paginas e um selo
        'fonte': url,
        'mcmv': cita_mcmv(texto),
    }


def coletar():
    out = []
    with rede.cliente() as c:
        for card in cards(c.get(f'{BASE}/imoveis/').text):
            r = c.get(card[0])
            if r.status_code == 200:
                out.append(parse(card[0], r.text, card))
    return out
