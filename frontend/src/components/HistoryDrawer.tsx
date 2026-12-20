"use client";

import type { HistoryItem } from "@/lib/types";

interface HistoryDrawerProps {
  open: boolean;
  items: HistoryItem[];
  loading: boolean;
  selectedId: string | null;
  onClose: () => void;
  onRefresh: () => void;
  onSelect: (item: HistoryItem) => void;
}

export function HistoryDrawer({
  open,
  items,
  loading,
  selectedId,
  onClose,
  onRefresh,
  onSelect,
}: HistoryDrawerProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/25 backdrop-blur-[1px]">
      <div className="fixed inset-0" onClick={onClose} aria-hidden="true" />
      <aside className="relative z-10 flex h-full w-full max-w-md flex-col border-l border-[#E2E8F0] bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-[#0F172A]">Query History</h2>
            <p className="text-xs text-[#64748B]">Recent runs logged in Supabase</p>
          </div>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onRefresh}
              className="rounded-md px-2 py-1 text-xs font-medium text-[#2563EB] hover:bg-blue-50"
            >
              Refresh
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-[#E2E8F0] px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-slate-50"
            >
              Close
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {loading ? (
            <p className="text-xs text-[#64748B]">Loading recent queries...</p>
          ) : items.length === 0 ? (
            <p className="text-xs text-[#64748B]">
              No saved queries yet, or backend is offline.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {items.map((item) => {
                const active = selectedId === item.id;
                const citationCount = item.citations?.length ?? 0;
                const latencySec = ((item.latency_ms ?? 0) / 1000).toFixed(2);
                const isRefused =
                  citationCount === 0 ||
                  (item.answer ?? "").toLowerCase().includes("could not find this information");
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => onSelect(item)}
                      className={`w-full rounded-xl border p-3.5 text-left transition ${
                        active
                          ? "border-[#2563EB] bg-blue-50/40 ring-1 ring-blue-200"
                          : "border-[#E2E8F0] bg-white hover:border-slate-300 hover:bg-slate-50/60"
                      }`}
                    >
                      <p className="line-clamp-2 text-xs font-medium leading-snug text-[#0F172A]">
                        {item.question}
                      </p>
                      <div className="mt-2 flex items-center justify-between text-[11px] text-[#64748B]">
                        <span
                          className={`rounded-full px-2 py-0.5 font-medium ${
                            isRefused
                              ? "bg-[#FFFBEB] text-[#D97706]"
                              : "bg-[#ECFDF5] text-[#059669]"
                          }`}
                        >
                          {isRefused
                            ? "Refused"
                            : `${citationCount} citation${
                                citationCount === 1 ? "" : "s"
                              }`}
                        </span>
                        <span className="font-mono">
                          {latencySec}s
                        </span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </aside>
    </div>
  );
}
