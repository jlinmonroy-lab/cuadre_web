/** El aviso que dejó la acción anterior (viene de una lista cerrada, por la dirección). `role="status"`: se anuncia sin quitar el foco de donde esté. */
export function KbNotice({ text }: { text: string | undefined }) {
  if (text === undefined) return null;
  return (
    <p role="status" className="max-w-[70ch] rounded-md border border-status-ok bg-status-ok-bg px-3 py-2.5 text-[14px] font-semibold text-status-ok">
      {text}
    </p>
  );
}
