import json,re,math,collections,hashlib,datetime,pathlib
root=pathlib.Path('/mnt/data');out=root/'RAG002_piloto_lexical_20261207';out.mkdir(exist_ok=True)
old=json.loads((root/'RAG-002_20261201_145214_piloto.json').read_text());q=old['consultas_rag_instrumentadas'][0]['consulta']
# deterministic unicode word tokenizer, no stopword removal to avoid hidden parameters
pat=re.compile(r'[^\W_]+',re.UNICODE)
def tok(s):return pat.findall(s.casefold())
def bm25(corpus,query,k1=1.5,b=.75):
 docs=[tok(c['index_text']) for c in corpus];N=len(docs);avg=sum(map(len,docs))/N
 dfs=collections.Counter(w for d in docs for w in set(d));qt=set(tok(query));res=[]
 for c,words in zip(corpus,docs):
  tf=collections.Counter(words);length=len(words);score=0.
  for w in qt:
   if w not in tf:continue
   idf=math.log(1+(N-dfs[w]+.5)/(dfs[w]+.5))
   score+=idf*tf[w]*(k1+1)/(tf[w]+k1*(1-b+b*length/avg))
  res.append((score,c))
 res.sort(key=lambda t:(-t[0],t[1]['id']))
 return [{'rank':i+1,'score_bm25':round(s,6),'id':c['id'],'documento':c['doc_path'],'contexto':bool(c['context']),'trecho':c['text'][:550]} for i,(s,c) in enumerate(res[:10])]
result={'tipo':'ensaio exploratorio BM25 puro; NAO E5/hibrido/reranker/A1','consulta':q,'origem_consulta':'RAG-002_20261201_145214_piloto.json','golden_set':'nao validado','parametros':{'k1':1.5,'b':.75,'tokenizacao':'regex unicode words, casefold, sem stemming nem stopwords','top_k':10},'variantes':{}}
for key in 'ABC':
 p=root/f'corpus-{key}.json';d=json.loads(p.read_text());v=bm25(d['chunks'],q);result['variantes'][key]={'quantidade':len(d['chunks']),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'top_10':v,'top_4_documentos':[a['documento'] for a in v[:4]]}
 print(key,[(r['rank'],round(r['score_bm25'],2),r['id'],r['documento'][:26]) for r in v[:4]])
(out/'ensaio_BM25_A_B_C.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
(out/'README.md').write_text('# RAG-002 — ensaio lexical exploratório A/B/C\n\nConsulta originada do piloto real de 01/12/2026. Três corpora de 341 chunks cada; índice BM25 independente por variante, mesmos parâmetros. **Não se trata de piloto híbrido E5 + reranker** e não permite declarar melhora da recuperação sem golden set. A comparação de Top-4/Top-10 registra somente ranking lexical.\n\nReproduzir: `python piloto_bm25.py` na pasta contendo os arquivos corpus-A/B/C e o JSON de consulta RAG-002, ou adaptar caminhos indicados no script.\n\nPendências: golden set anotado, E5-base, busca híbrida RRF, reranker e integração A1.\n')
(out/'piloto_bm25.py').write_text(pathlib.Path('/tmp/run_rag002.py').read_text())
print('folder:',out)
