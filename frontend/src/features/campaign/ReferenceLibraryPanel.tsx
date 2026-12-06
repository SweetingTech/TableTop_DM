import { useCallback, useState, type FormEvent } from "react";
import { Panel, Status } from "../../components/ui/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/States";
import {
  loadReferenceDocuments,
  searchReferences,
  uploadReference,
  type LibrarySection,
  type ReferenceHit,
} from "./api";
import { useCampaignRead } from "./useCampaignRead";

const sections = [
  { value: "DM_BOOKS", label: "DM Books" },
  { value: "LORE", label: "Lore" },
] as const;

export function ReferenceLibraryPanel({ worldId }: { worldId: string }) {
  const [section, setSection] = useState<LibrarySection>("DM_BOOKS");
  const load = useCallback((signal: AbortSignal) => loadReferenceDocuments(worldId, signal), [worldId]);
  const documents = useCampaignRead(load);
  return <Panel title="Private campaign library">
    <nav aria-label="Library sections" className="campaign-toolbar">
      {sections.map(tab =>
        <button className="button" type="button" key={tab.value}
          aria-pressed={section === tab.value} onClick={() => setSection(tab.value)}>
          {tab.label}
        </button>,
      )}
    </nav>
    <LibraryForms key={section} worldId={worldId} section={section} reload={documents.reload} />
    {documents.loading ? <LoadingState label="Loading PDF references" /> : null}
    {documents.error ? <ErrorState message={documents.error} retry={documents.reload} /> : null}
    {documents.data ? <ul className="campaign-activity">
      {documents.data.items.filter(row => row.section === section).map(row =>
        <li key={row.id}>
          <div>
            <strong>{row.title}</strong>
            {row.edition ? <span>{row.edition}</span> : null}
            {row.status === "NEEDS_OCR" ? <span>This PDF needs searchable text before it can be indexed.</span> : null}
            {row.failure && row.status === "FAILED" ? <span>Indexing failed · {row.failure}</span> : null}
          </div>
          <Status value={row.status} />
        </li>,
      )}
    </ul> : null}
  </Panel>;
}

function LibraryForms({ worldId, section, reload }: {
  worldId: string;
  section: LibrarySection;
  reload: () => void;
}) {
  const [uploading, setUploading] = useState(false);
  const [searching, setSearching] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [searchError, setSearchError] = useState("");
  const [results, setResults] = useState<ReferenceHit[] | null>(null);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const target = event.currentTarget;
    const form = new FormData(target);
    form.set("section", section);
    setUploading(true);
    setUploadError("");
    try {
      await uploadReference(worldId, form);
      target.reset();
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : "Upload failed.");
    } finally {
      setUploading(false);
      reload();
    }
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get("query") ?? "").trim();
    if (!query) return;
    setSearching(true);
    setSearchError("");
    setResults(null);
    try {
      setResults((await searchReferences(worldId, section, query)).items);
    } catch (error) {
      setSearchError(error instanceof Error ? error.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  return <div className="campaign-columns">
    <form onSubmit={event => { void upload(event); }}>
      <label>Title<input name="title" required maxLength={160} /></label>
      <label>Edition<input name="edition" maxLength={120} /></label>
      <label>PDF<input type="file" name="pdf" accept=".pdf,application/pdf" required /></label>
      <button className="button primary" type="submit" disabled={uploading}>
        {uploading ? "Uploading PDF…" : "Upload PDF"}
      </button>
      {uploadError ? <div role="alert">{uploadError}</div> : null}
    </form>
    <div>
      <form onSubmit={event => { void search(event); }}>
        <label>Search references<input name="query" required maxLength={800} /></label>
        <button className="button" type="submit" disabled={searching}>
          {searching ? "Searching…" : "Search"}
        </button>
      </form>
      {searchError ? <div role="alert">{searchError}</div> : null}
      {results ? (results.length ? <ol aria-label="Matching reference pages">
        {results.map(({ citation, excerpt }) =>
          <li key={[citation.document_id, citation.page, citation.ordinal].join(":")}>
            <a href={citation.source_url} target="_blank" rel="noreferrer">
              {[citation.title, citation.edition, citation.printed_page
                ? "Page " + citation.printed_page : "PDF page " + citation.page].filter(Boolean).join(" · ")}
            </a>
            <p>{excerpt}</p>
          </li>,
        )}
      </ol> : <EmptyState title="No matching pages" detail="Try the name of the rule or creature." />) : null}
    </div>
  </div>;
}
