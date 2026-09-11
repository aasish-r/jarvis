import { useEffect, useState } from "react";
import {
  listMergeCandidates,
  mergeHealthIssue,
  reverseHealthIssueMerge,
} from "../api/health";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import {
  type HealthIssueSummary,
  type HealthMerge,
  type HealthMergeCandidate,
} from "../types/health";
import { Button, Input, Modal } from "../ui";

export function HealthMergeDialog({
  issue,
  onClose,
  onChanged,
}: {
  issue: HealthIssueSummary;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { profile, role } = useHealthProfile();
  const profileUserId = role === "owner" ? undefined : profile?.user_id;
  const showExcerpts = role === "owner";
  const [candidates, setCandidates] = useState<HealthMergeCandidate[]>([]);
  const [destination, setDestination] = useState("");
  const [name, setName] = useState(issue.display_name);
  const [category, setCategory] = useState(issue.primary_category);
  const [merge, setMerge] = useState<HealthMerge>();

  useEffect(() => {
    void (profileUserId
      ? listMergeCandidates(issue.id, {}, profileUserId)
      : listMergeCandidates(issue.id)
    ).then((items) =>
      setCandidates(items.filter((item) => item.domain === issue.domain)),
    );
  }, [issue.id, issue.domain, profileUserId]);

  return (
    <Modal
      open
      onClose={onClose}
      title="Merge issue"
      size="md"
      ariaLabel="Merge health issues"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
          {merge ? (
            <Button
              variant="ghost"
              onClick={async () => {
                if (profileUserId) await reverseHealthIssueMerge(merge.id, profileUserId);
                else await reverseHealthIssueMerge(merge.id);
                onChanged();
              }}
            >
              Reverse merge
            </Button>
          ) : (
            <Button
              disabled={!destination || !name.trim()}
              onClick={async () => {
                const payload = {
                  destination_issue_id: destination,
                  canonical_name: name.trim(),
                  primary_category: category,
                };
                setMerge(
                  profileUserId
                    ? await mergeHealthIssue(issue.id, payload, profileUserId)
                    : await mergeHealthIssue(issue.id, payload),
                );
                onChanged();
              }}
            >
              Merge issues
            </Button>
          )}
        </>
      }
    >
      <div className="space-y-4">
        <div className="space-y-2">
          {candidates.map((item) => (
            <label
              key={item.id}
              className="block cursor-pointer rounded-md border border-border-default bg-bg-page p-3 text-sm text-text-secondary"
            >
              <input
                type="radio"
                name="destination"
                value={item.id}
                checked={destination === item.id}
                onChange={() => setDestination(item.id)}
                className="mr-2 accent-accent-gold"
              />
              {item.display_name} · {item.primary_category} · first{" "}
              {item.first_reported_date ?? "not recorded"} · latest{" "}
              {item.latest_reported_date ?? "not recorded"} ·{" "}
              {item.reported_day_count} reported days{" "}
              {showExcerpts &&
                item.recent_excerpts.map((excerpt) => (
                  <span
                    key={excerpt}
                    className="mt-1 block text-xs text-text-muted"
                  >
                    {excerpt}
                  </span>
                ))}
            </label>
          ))}
        </div>
        <label className="block">
          <span className="text-xs font-medium text-text-muted">
            Canonical name
          </span>
          <Input
            className="mt-1"
            aria-label="Canonical name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-text-muted">Category</span>
          <Input
            className="mt-1"
            aria-label="Category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          />
        </label>
        <p className="text-xs text-text-muted">
          All occurrences remain preserved under the canonical issue.
        </p>
      </div>
    </Modal>
  );
}
