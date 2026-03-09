"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import AppShell from "@/components/layout/AppShell";
import { searchContracts } from "@/lib/api";
import { sanitizeDisplayContractName } from "@/lib/utils";
import toast from "react-hot-toast";

function SearchPageContent() {
  const searchParams = useSearchParams();
  const [query, setQuery] = useState("");
  const [searchType, setSearchType] = useState("hybrid");
  const [results, setResults] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);

  const runSearch = async (queryValue: string, typeValue: string) => {
    const normalized = queryValue.trim();
    if (!normalized) {
      setResults([]);
      setSearched(false);
      return;
    }
    setLoading(true);
    setSearched(true);
    try {
      const res = await searchContracts(normalized, typeValue);
      setResults(res.results);
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    await runSearch(query, searchType);
  };

  useEffect(() => {
    const q = (searchParams.get("q") || "").trim();
    const type = (searchParams.get("type") || "hybrid").toLowerCase();
    const normalizedType = ["hybrid", "keyword", "semantic"].includes(type) ? type : "hybrid";
    setQuery(q);
    setSearchType(normalizedType);
    if (q) {
      runSearch(q, normalizedType);
    } else {
      setResults([]);
      setSearched(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  return (
    <AppShell>
      <div className="space-y-6">
        <h1 className="text-2xl font-bold text-gray-900">Search Contracts</h1>

        <form onSubmit={handleSearch} className="flex gap-3">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by keyword, clause, party name..."
            className="flex-1 rounded-lg border border-gray-300 px-4 py-2.5 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
          />
          <select
            value={searchType}
            onChange={(e) => setSearchType(e.target.value)}
            className="rounded-lg border border-gray-300 px-3 py-2.5 text-sm"
          >
            <option value="hybrid">Hybrid</option>
            <option value="keyword">Keyword</option>
            <option value="semantic">Semantic</option>
          </select>
          <button
            type="submit"
            disabled={loading}
            className="px-6 py-2.5 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 text-sm font-medium"
          >
            {loading ? "Searching..." : "Search"}
          </button>
        </form>

        {loading && (
          <div className="text-center py-8">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        )}

        {!loading && searched && results.length === 0 && (
          <p className="text-center text-gray-500 py-8">No results found</p>
        )}

        {!loading && results.length > 0 && (
          <div className="space-y-4">
            <p className="text-sm text-gray-500">{results.length} results</p>
            {results.map((r, i) => (
              <div key={i} className="bg-white rounded-xl shadow-sm p-5 hover:shadow-md transition-shadow">
                <div className="flex items-start justify-between">
                  <div className="flex-1">
                    {r.contract_id ? (
                      <Link
                        href={`/contracts/${r.contract_id}`}
                        className="text-primary-600 hover:text-primary-800 font-medium"
                      >
                        {sanitizeDisplayContractName(r.title) || "Contract result"}
                      </Link>
                    ) : (
                      <span className="font-medium text-slate-900">{sanitizeDisplayContractName(r.title) || "Search result"}</span>
                    )}
                    {r.contract_type && (
                      <span className="ml-2 text-xs bg-gray-100 px-2 py-0.5 rounded">
                        {r.contract_type}
                      </span>
                    )}
                    {r.page_number && (
                      <span className="ml-2 text-xs text-gray-400">
                        Page {r.page_number}
                      </span>
                    )}
                  </div>
                  <span className="text-xs text-gray-400">
                    Score: {(r.score * 100).toFixed(0)}%
                  </span>
                </div>
                <p className="text-sm text-gray-600 mt-2">{r.snippet}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}

export default function SearchPage() {
  return (
    <Suspense fallback={<AppShell><div className="py-8 text-sm text-gray-500">Loading search...</div></AppShell>}>
      <SearchPageContent />
    </Suspense>
  );
}
