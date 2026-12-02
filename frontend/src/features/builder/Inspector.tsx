// P05 노드 인스펙터: 백엔드 JSON Schema로 폼을 만든다(UI와 엔진이 같은 파라미터 정의를 쓴다).
import { useState } from "react";
import { HelpButton } from "../learning/Learning";
import { Badge, Card, Notice, SelectField } from "../../components/ui";
import { enumOf, type Issue, type JsonSchemaProp, type NodeTypeInfo, type SpecNode } from "./types";

export function Inspector({ node, types, issues, onChange, onSwap, comparisonEtag }: {
  node: SpecNode;
  types: NodeTypeInfo[];
  issues: Issue[];
  onChange: (params: Record<string, unknown>) => void;
  onSwap: (type: string) => void;
  comparisonEtag?: number;
}) {
  const t = types.find((x) => x.type === node.type);
  if (!t) return <Notice tone="err">알 수 없는 노드 타입이에요: {node.type}</Notice>;
  const props = t.params_schema.properties ?? {};
  // 같은 레인·같은 입출력 포트의 노드로만 바꿀 수 있다(가이드 모드 슬롯 교체)
  const swaps = types.filter((x) => x.lane === t.lane && x.output === t.output && x.inputs.join() === t.inputs.join());
  const mine = issues.filter((i) => i.node === node.id);

  return (
    <Card title={t.label} actions={<Badge tone={t.lane === "offline" ? "neutral" : "progress"}>{t.lane === "offline" ? "구축 레인" : "질문 레인"}</Badge>}>
      <p className="muted">{t.description}</p>
      <dl className="kv">
        <dt>노드 ID</dt>
        <dd className="mono">{node.id}</dd>
        <dt>입력 → 출력</dt>
        <dd>
          {t.inputs.length ? t.inputs.join(", ") : "없음"} → {t.output}
        </dd>
        <dt>개념</dt>
        <dd><HelpButton term={`node.${node.type}`} label={t.label} /></dd>
      </dl>
      {swaps.length > 1 && (
        <SelectField
          id={`swap-${node.id}`}
          label="노드 바꾸기"
          value={node.type}
          onChange={(e) => onSwap(e.target.value)}
          options={swaps.map((x) => ({ value: x.type, label: x.label }))}
          hint="같은 자리에 들어갈 수 있는 노드만 보여요. 바꾸면 파라미터는 기본값으로 시작해요."
        />
      )}
      {Object.keys(props).length === 0 && <p className="muted">설정할 파라미터가 없어요.</p>}
      {Object.entries(props).map(([key, p]) => (
        <div className="learning-param" key={`${node.id}-${key}`}>
          <ParamField id={`p-${node.id}-${key}`} name={key} prop={p} value={node.params[key] ?? p.default} onChange={(v) => onChange({ ...node.params, [key]: v })} />
          <HelpButton term={`param.${node.type}.${key}`} label={p.title ?? key} parameter={comparisonEtag !== undefined && ["number", "integer"].includes(p.type ?? "") && !node.type.startsWith("answer.") ? { node_id: node.id, parameter: key, etag: comparisonEtag } : undefined} />
        </div>
      ))}
      {mine.map((i) => (
        <Notice key={`${i.code}-${i.param ?? ""}`} tone="err">
          {i.message}
        </Notice>
      ))}
    </Card>
  );
}

function ParamField({ id, name, prop, value, onChange }: { id: string; name: string; prop: JsonSchemaProp; value: unknown; onChange: (v: unknown) => void }) {
  const label = prop.title ?? name;
  const options = enumOf(prop);
  if (options) {
    return <SelectField id={id} label={label} hint={prop.description} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} options={options.map((o) => ({ value: o, label: o }))} />;
  }
  if (prop.type === "integer" || prop.type === "number") {
    const range = [prop.minimum !== undefined ? `최소 ${prop.minimum}` : "", prop.maximum !== undefined ? `최대 ${prop.maximum}` : ""].filter(Boolean).join(" · ");
    return (
      <div className="field">
        <label className="field__label" htmlFor={id}>
          {label}
        </label>
        <input
          id={id}
          className="input"
          type="number"
          step={prop.type === "integer" ? 1 : 0.05}
          min={prop.minimum}
          max={prop.maximum}
          value={value === undefined || value === null ? "" : String(value)}
          onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))}
          aria-describedby={`${id}-hint`}
        />
        <p id={`${id}-hint`} className="field__hint">
          {[prop.description, range].filter(Boolean).join(" · ")}
        </p>
      </div>
    );
  }
  if (prop.type === "string") {
    return (
      <div className="field">
        <label className="field__label" htmlFor={id}>
          {label}
        </label>
        <input id={id} className="input" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
        {prop.description && <p className="field__hint">{prop.description}</p>}
      </div>
    );
  }
  return <JsonField id={id} label={label} hint={prop.description} value={value} onChange={onChange} />;
}

function JsonField({ id, label, hint, value, onChange }: { id: string; label: string; hint?: string; value: unknown; onChange: (v: unknown) => void }) {
  const [text, setText] = useState(() => JSON.stringify(value ?? {}, null, 1));
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        {label} (JSON)
      </label>
      <textarea
        id={id}
        className="input mono"
        rows={4}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          try {
            onChange(JSON.parse(e.target.value || "{}"));
            setErr(null);
          } catch {
            setErr("JSON 형식이 올바르지 않아요");
          }
        }}
      />
      {hint && <p className="field__hint">{hint}</p>}
      {err && (
        <p className="field__error" role="alert">
          {err}
        </p>
      )}
    </div>
  );
}
