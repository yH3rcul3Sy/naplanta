import json, re, time, unicodedata
import httpx
from naplanta.config import CACHE as PASTA_CACHE, UA_OSM
from naplanta.dominio.coordenadas import no_brasil

URL = 'https://nominatim.openstreetmap.org'
UA = {'User-Agent': UA_OSM}
CACHE = PASTA_CACHE / 'geo.json'
cache = json.loads(CACHE.read_text(encoding='utf8')) if CACHE.exists() else {}


def _get(path, **params):
    key = path + json.dumps(params, sort_keys=True)
    if key not in cache:
        for tentativa in range(3):  # 429/5xx do Nominatim costuma passar em segundos
            time.sleep(1 if tentativa == 0 else 10)  # politica do Nominatim: 1 req/s
            try:
                r = httpx.get(f'{URL}/{path}', params={**params, 'format': 'jsonv2', 'addressdetails': 1},
                              headers=UA, timeout=30)
                r.raise_for_status()  # pagina de erro nunca entra no cache
                cache[key] = r.json()
                break
            except (httpx.HTTPError, ValueError):
                if tentativa == 2:
                    raise  # Nominatim fora do ar: a coleta para sem gravar nada e os dados de ontem ficam no ar
    return cache[key]


def salvar():
    """Grava o cache uma vez ao fim da coleta (o arquivo tem 2 MB; regravar a cada endereco novo custava minutos)."""
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding='utf8')


def _cidade(a):
    return a.get('city') or a.get('town') or a.get('municipality') or a.get('village')


def _sem_acento(s):
    return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower().strip()


assert _sem_acento('São Paulo ') == 'sao paulo' and _sem_acento(None) == ''


def na_cidade(lat, lng, cidade):
    a = _get('reverse', lat=lat, lon=lng, zoom=10).get('address', {})  # ponto no mar volta sem endereco
    # no DF o OSM devolve a regiao administrativa (Ceilandia, Recanto das Emas), e o municipio e todo Brasilia
    if _sem_acento(cidade) == 'brasilia' and a.get('ISO3166-2-lvl4') == 'BR-DF':
        return True
    return _sem_acento(_cidade(a)) == _sem_acento(cidade)


ABREV = {'av.': 'Avenida', 'av': 'Avenida', 'r.': 'Rua', 'r': 'Rua', 'est.': 'Estrada', 'est': 'Estrada',
         'estr.': 'Estrada', 'al.': 'Alameda', 'rod.': 'Rodovia', 'tv.': 'Travessa'}


NAO = r'(?i)[a-z]?\d|[A-Z]{2}$|n?\s?[º°]|s/?n\b|cep\b|lote|lt\b|quadra|qd\b|[aá]rea\b|gb\b|pal\b|km\b|(av|r|rua|avenida|al|alameda|est|estr|estrada|rod|rodovia|tv|travessa|pq|praca|praça)\b'


def _bairro(e):
    """Primeiro trecho depois da rua que nao e numero, lote, CEP nem outra rua; a cidade encerra a busca (depois dela vem
    o estado): 'Rua X, 178 - Areia Branca, Salvador - BA' -> 'Areia Branca'. So vale com a cidade ja conhecida."""
    cidade, fim = e.get('cidade') or '', {_sem_acento(e.get('cidade')), _sem_acento(e.get('uf'))}
    resto = (e.get('endereco') or '').partition(',')[2]
    if cidade:
        resto = resto.replace(f'. {cidade}', f', {cidade}')  # Cury: "Mooca. São Paulo - SP"
    for p in re.split(r'[,|–]|\s-|-\s|\s/\s|(?<=[^\W\d_]{4})\.\s', resto):  # "Lapa. São Paulo" separa; "Jd. Nathalie" nao
        p = p.strip(' .')
        if _sem_acento(p) in fim:
            return None
        if len(p) > 1 and not re.match(NAO, p):
            return p
    return None


assert _bairro({'endereco': 'Rua Viver Cassage, 178, Areia Branca', 'cidade': 'Salvador'}) == 'Areia Branca'
assert _bairro({'endereco': 'Av. Sen. Roberto Símonsen, 1545 - Jardim Imperador, Suzano - SP', 'cidade': 'Suzano', 'uf': 'SP'}) == 'Jardim Imperador'
assert _bairro({'endereco': 'Rua Projetada A, S/N', 'cidade': 'Fortaleza'}) is None
assert _bairro({'endereco': 'Av. Fumio Horii, 650 - Vila Braz Cubas - Mogi das Cruzes/SP', 'cidade': 'Mogi das Cruzes'}) == 'Vila Braz Cubas'
assert _bairro({'endereco': 'R. Fortunato Ferraz, 851 - Lapa, São Paulo - SP, 05093-000', 'cidade': 'São Paulo', 'uf': 'SP'}) == 'Lapa'
assert _bairro({'endereco': 'Av. Francisco Rodrigues Filho, 3.601 | Vila Suissa', 'cidade': 'Mogi das Cruzes'}) == 'Vila Suissa'
assert _bairro({'endereco': 'Rua da Mooca, 1290, Mooca. São Paulo - SP', 'cidade': 'São Paulo'}) == 'Mooca'
assert _bairro({'endereco': 'Avenida do Estado, 2888, Sé. São Paulo - SP', 'cidade': 'São Paulo'}) == 'Sé'
assert _bairro({'endereco': 'Av. Francisco Rodrigues Filho, 2002, Mogi das Cruzes. São Paulo - SP', 'cidade': 'Mogi das Cruzes'}) is None
assert _bairro({'endereco': 'Rua Copas, 200. Santo André - SP', 'cidade': 'Santo André'}) is None
assert _bairro({'endereco': 'Estr. Rikio Suenaga, 1291 - Jd. Nathalie, Mogi das Cruzes, SP, 08725-655', 'cidade': 'Mogi das Cruzes'}) == 'Jd. Nathalie'
assert _bairro({'endereco': 'Aruã Brisas, Av. das Américas - Mogi das Cruzes, SP, 08771-000', 'cidade': 'Mogi das Cruzes'}) is None
assert _bairro({'endereco': 'Estrada de Ouro Fino, km 11,2 – Santa Isabel', 'cidade': 'Santa Isabel'}) is None
assert _bairro({'endereco': 'R. Nadim Ruston, 305 - LT 07 QD A- Jardim das Oliveiras, Jacareí - SP', 'cidade': 'Jacareí'}) == 'Jardim das Oliveiras'


def _tentativas(e):
    """Do mais preciso ao mais aproximado: (parametros da busca, filtro do resultado, None ou 'bairro'/'cidade')."""
    cidade, end, todo = e['cidade'], (e.get('endereco') or '').replace('|', ','), lambda r: True
    if end:  # o Nominatim erra enderecos longos e abreviados
        yield {'q': end if not cidade or cidade in end else f'{end}, {cidade}'}, todo, None
        if cep := re.search(r'\d{5}-?\d{3}', end):
            yield {'postalcode': cep[0]}, todo, None
        rua = re.split(r'[,–-]', end)[0].split()
        if rua and cidade:
            rua[0] = ABREV.get(rua[0].lower(), rua[0])
            yield {'street': ' '.join(rua), 'city': cidade}, todo, None
            # sem tipo e titulo: a fonte escreve "Rua Professor X" e o OSM tem "Rua Professora X"
            nucleo = re.sub(r'(?i)^(?:rua|avenida|estrada|alameda|travessa|rodovia)\s+(?:(?:professora?|prof\.?|doutora?|dra?\.?|'
                            r'engenheir[oa]|eng\.?|coronel|cel\.?|senador|sen\.?|padre|pe\.?)\s+)?', '', ' '.join(rua))
            if nucleo != ' '.join(rua):
                yield {'q': f'{nucleo}, {cidade}'}, lambda r: r.get('category') == 'highway', None
    if cidade:  # o predio pelo nome; na falta dele, o bairro, marcado como aproximado (centro da cidade nao serve)
        yield {'q': f"{e['nome']}, {cidade}", 'limit': 3}, \
            lambda r: r.get('category') in PREDIO and mesmo_nome(e['nome'], r.get('name') or ''), None
        if bairro := _bairro(e):
            yield {'q': f'{bairro}, {cidade}'}, todo, 'bairro'
        # nomes como "Estação Ermelino" ou "Parque São Domingos" sao o bairro ou a estacao ao lado
        nome = re.sub(rf"(?i)^{re.escape(e.get('construtora') or '')}\s+|\s+(?:[IV]+|\d+)$", '', e['nome'])
        yield {'q': f'{nome}, {cidade}'}, lambda r: r.get('category') in ('place', 'boundary', 'railway', 'highway'), 'bairro'


def a_cidade(r, cidade):
    """A busca vaga ("GFR Mogi" -> "Mogi", "km 11, Santa Isabel") devolve o proprio municipio: o pino cairia no centro."""
    return r.get('category') in ('boundary', 'place') and _sem_acento(r.get('name')) == _sem_acento(cidade)


assert a_cidade({'category': 'boundary', 'name': 'Mogi das Cruzes'}, 'Mogi das Cruzes')
assert not a_cidade({'category': 'place', 'name': 'Reserva Ibirapitanga'}, 'Santa Isabel')


def _procurar(e):
    for params, serve, aprox in _tentativas(e):
        for r in _get('search', countrycodes='br', **{'limit': 1, **params}):
            lat, lng = float(r['lat']), float(r['lon'])
            if serve(r) and not a_cidade(r, e['cidade']) and (not e['cidade'] or na_cidade(lat, lng, e['cidade'])):
                return lat, lng, aprox
    return _na_rua(e)


PHOTON = 'https://photon.komoot.io/api/'


def _photon(q):
    key = 'photon' + q
    if key not in cache:
        for espera in (1, 5, 15):  # servico gratuito: no maximo 1 req/s, e 429 quando passa disso
            time.sleep(espera)
            try:
                r = httpx.get(PHOTON, params={'q': q, 'limit': 1}, headers=UA, timeout=30)
            except httpx.HTTPError:
                continue
            if r.status_code == 200:
                break
        else:
            return []  # reserva: fora do ar so deixa sem pino, nao derruba a coleta
        cache[key] = r.json().get('features') or []
    return cache[key]


def mesma_rua(rua, osm):
    """Metade ou mais das palavras da rua (fora tipo e titulos) no nome do OSM: o Photon aceita erro de grafia,
    mas tambem devolve qualquer coisa parecida (cemiterio, aeroporto, a rua vizinha de nome quase igual)."""
    tirar = {'rua', 'avenida', 'estrada', 'alameda', 'travessa', 'rodovia', 'presidente', 'professor', 'professora',
             'doutor', 'vereador', 'coronel', 'engenheiro', 'senador', 'padre'}
    lp = [w for w in re.findall(r'[a-z0-9]{3,}', _sem_acento(rua)) if w not in tirar]
    o = {w for w in re.findall(r'[a-z0-9]{3,}', _sem_acento(osm)) if w not in tirar}
    # o ultimo nome (o sobrenome) separa ruas parecidas: "Jose Aparecido Custodio" x "Jose Aparecido de Andrade"
    return bool(lp) and lp[-1] in o and len(set(lp) & o) * 2 >= len(set(lp))


assert mesma_rua('R. Pres. João Café Filho', 'Rua Presidente João Café Filho')
assert mesma_rua('Rua Sigehari Ieiri', 'Rua Sigenari Ieire') is False  # grafia muito diferente: fica sem pino
assert not mesma_rua('Av. Lázaro Maciel do Carmo', 'Avenida Paulo do Carmo Monteiro')
assert not mesma_rua('Rua José Aparecido Custódio', 'Rua José Aparecido de Andrade')


def _na_rua(e):
    """Ultimo recurso: a rua do endereco no Photon (mesmo mapa do OSM, busca tolerante a grafia), so se for uma rua,
    com nome batendo e na cidade certa. O pino fica na rua, nao no numero: marcado como aproximado."""
    partes = [p.strip() for p in re.split(r'[,–]| - ', e.get('endereco') or '')]
    if not (partes[0] and e['cidade'] and re.match(r'(?i)(rua|r\.|av\.?|avenida|estrada|alameda|travessa|rodovia)\s', partes[0])):
        return None
    numero = next((p for p in partes[1:3] if re.fullmatch(r'n?º?\s*\d+', p)), '')
    for f in _photon(f"{partes[0]} {numero}, {e['cidade']}".replace(' ,', ',')):
        prop, (lng, lat) = f['properties'], f['geometry']['coordinates']
        if prop.get('osm_key') == 'highway' and mesma_rua(partes[0], prop.get('name') or prop.get('street') or '') \
                and _sem_acento(prop.get('city') or prop.get('county')) == _sem_acento(e['cidade']):
            return lat, lng, 'rua'


GENERICAS = {'residencial', 'condominio', 'edificio', 'resort', 'park', 'parque', 'jardim', 'jardins', 'life', 'home', 'clube',
             'club', 'vila', 'das', 'dos', 'del', 'the', 'metrocasa', 'vibra', 'viva', 'sou', 'mais'}


def _palavras(s):
    return {w for w in re.findall(r'[a-z0-9]{3,}', _sem_acento(s)) if w not in GENERICAS}


ROMANOS = {'i': '1', 'ii': '2', 'iii': '3', 'iv': '4'}


def _numeros(s):  # fase/torre: "Meu Lar Mogi 2" e "Meu Lar Mogi II" sao o mesmo; sem numero vale como 1
    return {ROMANOS.get(w, w) for w in re.findall(r'\b(?:\d+|i{1,3}|iv)\b', _sem_acento(s))}


def mesmo_nome(nome, osm):  # todas as palavras do empreendimento no nome do OSM, e o mesmo numero de fase
    n_osm = _numeros(osm)
    return bool(_palavras(nome)) and _palavras(nome) <= _palavras(osm) and (not n_osm or n_osm == (_numeros(nome) or {'1'}))


assert mesmo_nome('Residencial Way', 'Way Loft') and mesmo_nome('Stories - Belém', 'Condomínio Stories Home Belém')
assert not mesmo_nome('Urban Barra Funda', 'Edifício Urban Office') and not mesmo_nome('Jardim Dos Ipês', 'Rua Jardim')
assert mesmo_nome('Meu Lar Mogi', 'Meu Lar Mogi I') and not mesmo_nome('Meu Lar Mogi', 'Meu Lar Mogi II')
assert mesmo_nome('Meu Lar Mogi 2', 'Meu Lar Mogi II') and mesmo_nome('Duetto', 'Duetto Damebe Residence')


PREDIO = ('building', 'landuse', 'leisure')


def pelo_nome(e):
    """Predio com o mesmo nome no OpenStreetMap, perto do ponto atual; None se nao houver."""
    for r in _get('search', q=f"{e['nome']}, {e['cidade']}", countrycodes='br', limit=3):
        if r.get('category') in PREDIO and mesmo_nome(e['nome'], r.get('name') or '') \
                and abs(float(r['lat']) - e['lat']) < 0.02 and abs(float(r['lon']) - e['lng']) < 0.02:  # ~2 km
            return float(r['lat']), float(r['lon'])


def no_predio(dados):
    """Leva o pino ao predio de mesmo nome no OpenStreetMap, quando ele existe: a fonte costuma dar o estande de vendas
    (Cury, ~100 m ao lado) ou so a rua (Way e Duetto caiam no CEP da avenida), e o mapa mostra o predio com o nome."""
    for e in dados:
        if e.get('lat') is not None and e.get('cidade') and (p := pelo_nome(e)):
            e['lat'], e['lng'] = p
            e.pop('aprox', None)


def completar(e):
    e.setdefault('cidade', None); e.setdefault('uf', None)
    if not e['cidade'] and (m := re.search(r'([^\W\d_][^,.\d/-]+?)\s*[-/]\s*([A-Z]{2})\s*$', e.get('endereco') or '')):
        e['cidade'], e['uf'] = m[1].strip(), m[2]  # "..., Santa Rosa. Niterói - RJ"
    # fontes erram coordenadas: sinal trocado (Cury Jaguare caia na Arabia) ou lng = lat (Tenda Sete Lagoas no Atlantico)
    if e['lat'] is not None and not no_brasil(e['lat'], e['lng']):
        e['lat'], e['lng'] = (-abs(e['lat']), -abs(e['lng'])) if no_brasil(-abs(e['lat']), -abs(e['lng'])) else (None, None)
    # a Tenda publica pontos no mar (Recife, Fortaleza) ou em outra cidade (Salvador -> Camacari)
    if e['lat'] is not None and e['cidade'] and not na_cidade(e['lat'], e['lng'], e['cidade']):
        e['lat'] = e['lng'] = None
    if e['lat'] is None and (achado := _procurar(e)):
        e['lat'], e['lng'], aprox = achado
        if aprox:
            e['aprox'] = aprox
    if e['lat'] is not None and not (e['cidade'] and e['uf']):  # a Arbore traz a cidade sem a UF em algumas paginas
        a = _get('reverse', lat=e['lat'], lon=e['lng'], zoom=10).get('address', {})
        e['cidade'], e['uf'] = e['cidade'] or _cidade(a), e['uf'] or a.get('ISO3166-2-lvl4', '').removeprefix('BR-') or None
    e['bairro'] = e.get('bairro') or _bairro(e)  # por ultimo, com a cidade ja conhecida; publicado: filtro por bairro no site
    return e
