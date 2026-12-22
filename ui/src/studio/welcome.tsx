import { useState } from "preact/hooks";
import type { Status } from "../common/api";
import { Button, Tag } from "../common/ui";
import { Answers, Downloads } from "./engines";
import { Folders } from "./storage";

/** First start: choose folders, download, done. */
export function Welcome({ status, refresh, done }: { status: Status; refresh: () => Promise<void>; done: () => void }) {
  const [step, setStep] = useState(status.storage.chosen ? 1 : 0), [cloud, setCloud] = useState(false), langs = Object.values(status.languages), ready = langs.some((l) => l.hear && l.speak.length) && status.answering.ready;
  return <div class="center"><div class="brand" style={{ padding: 0, fontSize: "17px" }}><img src="/icon.svg" alt="" />OpenAvatar Studio</div><div class="steps">{["Folders", "Downloads"].map((t, i) => (i === step ? <b key={t}>{i + 1}. {t}</b> : <span key={t}>{i + 1}. {t}</span>))}</div>
    {step === 0 ? <><div><h1>Where should your files go?</h1><p class="lead">Choose folders with enough room: the recommended models need about 15 GB. You can move them later.</p></div><Folders first done={() => setStep(1)} /></>
      : <><div><h1>Give the avatar ears, a voice and a mind</h1><p class="lead">Everything runs on this PC once it is downloaded. You can look around while it loads.</p></div><Downloads refresh={refresh} status={status} first />
        {!cloud ? <Button kind="quiet" onClick={() => setCloud(true)}>I would rather use a cloud service for the answers</Button> : <Answers status={status} refresh={refresh} />}
        <div class="actions">{langs.map((l) => <Tag key={l.name} tone={l.hear && l.speak.length ? "good" : ""}>{l.native}</Tag>)}<Button kind={ready ? "main" : ""} onClick={done}>{ready ? "Start" : "Look around now"}</Button></div></>}</div>;
}
