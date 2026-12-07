import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";

/** Fake Instagram DM thread that goes through the real webhook intake + worker. Dev only. */
export default function Simulator() {
  const [senderId, setSenderId] = useState("demo_user");
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [mediaUrl, setMediaUrl] = useState("");
  const [mediaType, setMediaType] = useState("image");
  const [error, setError] = useState(null);
  const [uploading, setUploading] = useState(false);
  const bottom = useRef(null);

  const refresh = useCallback(() => {
    api.conversation(senderId).then(setMessages).catch((e) => setError(e.message));
  }, [senderId]);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 1500);
    return () => clearInterval(t);
  }, [refresh]);

  useEffect(() => bottom.current?.scrollIntoView({ behavior: "smooth" }), [messages.length]);

  async function send(body) {
    setError(null);
    try {
      await api.simulate({ sender_id: senderId, ...body });
      setTimeout(refresh, 300);
    } catch (e) {
      setError(e.message);
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    if (!text.trim() && !mediaUrl.trim()) return;
    send({ text: text.trim() || null, media_url: mediaUrl.trim() || null, media_type: mediaType });
    setText("");
    setMediaUrl("");
  }

  async function onUpload(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const { url, media_type } = await api.upload(file);
      setMediaUrl(url);
      setMediaType(media_type);
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  }

  function sharePin() {
    const lat = prompt("Latitude", "37.5308");
    const lng = lat && prompt("Longitude", "-121.9195");
    if (lat && lng) send({ latitude: parseFloat(lat), longitude: parseFloat(lng) });
  }

  const lastBot = [...messages].reverse().find((m) => m.direction === "out");

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
        Simulates Instagram DMs through the real webhook and worker pipeline. With no <code>IG_ACCESS_TOKEN</code>, bot replies show up here instead of on Instagram.
      </div>

      <div className="flex items-center gap-2 text-sm">
        <label className="text-slate-600">Sender ID</label>
        <input value={senderId} onChange={(e) => setSenderId(e.target.value)} className="rounded border border-slate-300 px-2 py-1" />
        <button
          onClick={() => api.resetConversation(senderId).then(refresh)}
          className="ml-auto rounded border border-slate-300 px-3 py-1 text-slate-700 hover:bg-slate-100"
        >
          Reset conversation
        </button>
      </div>

      <div className="h-[28rem] space-y-2 overflow-y-auto rounded-lg border border-slate-200 bg-white p-4">
        {messages.length === 0 && <p className="text-center text-sm text-slate-400">Send a photo to start a report.</p>}
        {messages.map((m) => (
          <div key={m.id} className={`flex ${m.direction === "out" ? "justify-start" : "justify-end"}`}>
            <div className={`max-w-[80%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-sm ${m.direction === "out" ? "bg-slate-100" : "bg-blue-600 text-white"}`}>
              {m.text}
            </div>
          </div>
        ))}
        <div ref={bottom} />
      </div>

      {lastBot?.quick_replies && (
        <div className="flex flex-wrap gap-2">
          {lastBot.quick_replies.map((q) => (
            <button
              key={q.payload}
              onClick={() => send({ quick_reply_payload: q.payload, text: q.title })}
              className="rounded-full border border-blue-600 px-4 py-1 text-sm text-blue-600 hover:bg-blue-50"
            >
              {q.title}
            </button>
          ))}
        </div>
      )}

      {error && <div className="rounded bg-red-50 p-3 text-sm text-red-700">{error}</div>}

      <form onSubmit={onSubmit} className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex gap-2">
          <input
            value={mediaUrl}
            onChange={(e) => setMediaUrl(e.target.value)}
            placeholder="Photo/video URL (optional)"
            className="flex-1 rounded border border-slate-300 px-2 py-1.5 text-sm"
          />
          <select value={mediaType} onChange={(e) => setMediaType(e.target.value)} className="rounded border border-slate-300 px-2 text-sm">
            <option value="image">image</option>
            <option value="video">video</option>
          </select>
          <label className="cursor-pointer rounded border border-slate-300 px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100">
            {uploading ? "uploading…" : "upload"}
            <input type="file" accept="image/*,video/*" className="hidden" onChange={onUpload} disabled={uploading} />
          </label>
        </div>
        <div className="flex gap-2">
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Message text"
            className="flex-1 rounded border border-slate-300 px-2 py-1.5 text-sm"
          />
          <button type="button" onClick={sharePin} className="rounded border border-slate-300 px-3 text-sm hover:bg-slate-100" title="Share location pin">📍</button>
          <button className="rounded bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-700">Send</button>
        </div>
      </form>
    </div>
  );
}
