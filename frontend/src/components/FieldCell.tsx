import { Check, Eraser } from "lucide-react";
import { useState } from "react";
import type { FieldKey, ScanItem } from "../lib/types";
import { lecturesUtiles } from "../lib/mots";
import { FIELD_LABEL, fieldState } from "../lib/scanValidation";
import type { Patch } from "./NameField";
import { StatusBadge } from "./StatusBadge";

/** Dose, fréquence ou durée : la lecture, sa fiabilité, les deux lectures brutes, et les moyens de trancher. */
export function FieldCell({ item, field, apply, busy }: { item: ScanItem; field: FieldKey; apply: (p: Patch) => Promise<boolean>; busy: boolean }) {
  const info = item.fields[field];
  const state = fieldState(item, field);
  const corrected = field in (item.corrections ?? {});
  const shown = corrected ? (item.corrections[field] as string | null) : info.value;
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState("");
  const options = Object.entries(info.conflicts ?? {}).filter(([, v]) => v);
  const lectures = state === "user" || options.length > 0 ? [] : lecturesUtiles(info.readings);       // les boutons montrent déjà les deux valeurs

  const save = async (v: string) => { if (await apply({ [field]: v })) setEdit(false); };

  return (
    <div className={`fcell s-${state}`}>
      <div className="lab"><span>{FIELD_LABEL[field].toUpperCase()}</span><StatusBadge state={state} confidence={info.confidence} /></div>
      {!edit ? (
        <div style={{ fontWeight: 700, minHeight: "1.5em" }}>{shown || <span className="faint">non indiqué</span>}</div>
      ) : (
        <form className="row" onSubmit={(e) => { e.preventDefault(); void save(text.trim()); }}>
          <input className="input" autoFocus value={text} maxLength={60} onChange={(e) => setText(e.target.value)} aria-label={`Corriger : ${FIELD_LABEL[field]}`} />
          <button className="btn sm primary" type="submit" disabled={busy}>OK</button>
        </form>
      )}
      {(state === "conflict" || state === "uncertain") && options.length > 0 && (
        <div className="reads" aria-label="Choisir une des lectures">
          {options.map(([engine, v]) => <button key={engine} type="button" className="chip" disabled={busy} onClick={() => void save(v)}>{v}</button>)}
        </div>
      )}
      {lectures.length > 0 && <div className="reads">{lectures.map((l) => <span key={l.titre} className="read">{l.titre} : <b>{l.valeur}</b></span>)}</div>}
      <div className="row">
        {state === "uncertain" && shown && options.length === 0 && <button type="button" className="btn sm" disabled={busy} onClick={() => void save(shown)}><Check size={14} /> C’est exact</button>}
        <button type="button" className="btn sm ghost" disabled={busy} onClick={() => { setText(shown ?? ""); setEdit(!edit); }}>Corriger</button>
        {state === "missing" && !corrected && <button type="button" className="btn sm ghost" disabled={busy} onClick={() => void save("")} title="Confirmer que ce champ reste vide"><Eraser size={14} /> Laisser vide</button>}
      </div>
    </div>
  );
}
