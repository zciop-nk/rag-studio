import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { Button, Card, Notice, SelectField, TextField } from "../components/ui";

type Domain = { id: number; name: string; qrels: string; run: string };
type Score = { id: string; subtrack: string; split: string; release: string; engine: string; engine_version: string; macro: number; domains: { domain: string; topics: number; ndcg_at_10: number }[] };

export function OfficialScorerPanel({ pid }: { pid: string }) {
  const qc = useQueryClient();
  const path = `/projects/${pid}/official-scores`;
  const history = useQuery({ queryKey: ["official-scores", pid], queryFn: () => api.get<Score[]>(path) });
  const [release, setRelease] = useState("");
  const [subtrack, setSubtrack] = useState("1a");
  const [split, setSplit] = useState("dev");
  const [domains, setDomains] = useState<Domain[]>([{ id: 0, name: "", qrels: "", run: "" }]);
  const nextId = useRef(1);
  const [selected, setSelected] = useState("");
  const mutation = useMutation({
    mutationFn: () => api.post<Score>(path, { benchmark: "reteco", subtrack, split, release, domains: domains.map(({ name, qrels, run }) => ({ name, qrels, run })) }),
    onSuccess: (r) => { setSelected(r.id); void qc.invalidateQueries({ queryKey: ["official-scores", pid] }); },
  });
  const result = history.data?.find((r) => r.id === selected) ?? history.data?.[0];
  const update = (id: number, key: "name" | "qrels" | "run", value: string) => setDomains((old) => old.map((d) => d.id === id ? { ...d, [key]: value } : d));
  return (
    <Card title="대회 공식 지표 · RETECO">
      <Notice tone="neutral">공식 지표 nDCG@10의 로컬 계산이에요. 주최 측 검증 점수나 제출 결과가 아니며, 일반 RAG 지표와 비교하지 않아요. 원본 topic/document ID가 필요해요. train/dev만 지원하고 외부 전송은 없어요.</Notice>
      <div className="grid-cols-2">
        <TextField id="score-release" label="데이터 릴리스" value={release} onChange={(e) => setRelease(e.target.value)} placeholder="v1.1" />
        <SelectField id="score-subtrack" label="서브트랙" value={subtrack} onChange={(e) => setSubtrack(e.target.value)} options={["1a", "1b", "2a", "2c"].map((v) => ({ value: v, label: v }))} />
        <SelectField id="score-split" label="데이터 분할" value={split} onChange={(e) => setSplit(e.target.value)} options={["dev", "train"].map((v) => ({ value: v, label: v }))} />
      </div>
      {domains.map((d, i) => <div key={d.id}>
        <TextField id={`score-domain-${d.id}`} label={`도메인 ${i + 1}`} value={d.name} onChange={(e) => update(d.id, "name", e.target.value)} />
        <div className="grid-cols-2">
          <div className="field"><label htmlFor={`score-qrels-${d.id}`}>qrels {i + 1} (qid 0 docid rel)</label><textarea id={`score-qrels-${d.id}`} className="input" rows={4} value={d.qrels} onChange={(e) => update(d.id, "qrels", e.target.value)} /></div>
          <div className="field"><label htmlFor={`score-run-${d.id}`}>TREC run {i + 1} (qid Q0 docid rank score tag)</label><textarea id={`score-run-${d.id}`} className="input" rows={4} value={d.run} onChange={(e) => update(d.id, "run", e.target.value)} /></div>
        </div>
        {i > 0 && <Button onClick={() => setDomains((old) => old.filter((x) => x.id !== d.id))}>도메인 {i + 1} 제거</Button>}
      </div>)}
      <div className="row wrap">
        <Button disabled={domains.length >= 20} onClick={() => { const id = nextId.current++; setDomains((old) => [...old, { id, name: "", qrels: "", run: "" }]); }}>도메인 추가</Button>
        <Button variant="primary" disabled={mutation.isPending || !release.trim() || domains.some((d) => !d.name.trim() || !d.qrels.trim() || !d.run.trim())} onClick={() => mutation.mutate()}>로컬 공식 지표 계산</Button>
      </div>
      {mutation.isError && <Notice tone="err">{errorMessage(mutation.error)}</Notice>}
      {history.isError && <Notice tone="err">{errorMessage(history.error)}</Notice>}
      {result && <>
        <SelectField id="score-history" label="채점 이력" value={result.id} onChange={(e) => setSelected(e.target.value)} options={(history.data ?? []).map((r) => ({ value: r.id, label: `${r.release} · ${r.subtrack} · ${r.split} · ${r.id}` }))} />
        <p><strong>입력 도메인 macro nDCG@10: {result.macro.toFixed(4)}</strong> · {result.engine} {result.engine_version}</p>
        <table className="table"><thead><tr><th>도메인</th><th>topic 수</th><th>nDCG@10</th></tr></thead><tbody>{result.domains.map((d) => <tr key={d.domain}><td>{d.domain}</td><td>{d.topics}</td><td>{d.ndcg_at_10.toFixed(4)}</td></tr>)}</tbody></table>
      </>}
    </Card>
  );
}
