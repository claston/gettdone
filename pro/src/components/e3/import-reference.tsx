const importTime = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "medium",
});

export function formatImportTime(timestamp?: string) {
  if (!timestamp) return "";
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime()) ? "" : importTime.format(date);
}

export function ImportReference({
  timestamp,
  jobId,
  id,
}: {
  timestamp?: string;
  jobId?: string;
  id?: string;
}) {
  const time = formatImportTime(timestamp);
  if (!time && !jobId) return null;
  return (
    <span className="e3-import-reference" id={id}>
      {time && (
        <>
          Importado em <time dateTime={timestamp}>{time}</time>
          {jobId && " · "}
        </>
      )}
      {jobId && (
        <>
          ID da importação <bdi>{jobId}</bdi>
        </>
      )}
    </span>
  );
}
