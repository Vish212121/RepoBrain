interface QueryComposerProps {
  question: string;
  loading: boolean;
  onQuestionChange: (question: string) => void;
  onSubmit: () => void;
  memory?: boolean;
}

export default function QueryComposer({ question, loading, onQuestionChange, onSubmit, memory }: QueryComposerProps) {
  return (
    <><label className="composer-label" htmlFor="repository-question">{memory ? "Search your saved findings" : "Your question"}</label><div className="composer">
      <textarea
        id="repository-question"
        aria-describedby="query-shortcut"
        value={question}
        onChange={(event) => onQuestionChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) { event.preventDefault(); if (!loading && question.trim()) onSubmit(); }
        }}
        placeholder={memory ? "Search saved findings by topic or file…" : "Ask about contributors, commits, files, or repository history…"}
        rows={2}
      />
      <button className="ask-button" onClick={onSubmit} disabled={loading || !question.trim()}>
        {loading ? "Searching…" : memory ? "Search findings" : "Ask question"}
        <span aria-hidden="true">↗</span>
      </button>
    </div></>
  );
}
