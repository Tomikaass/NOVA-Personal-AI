---
name: research-official-sources
description: Research a topic using web search, prioritizing official documentation and primary sources, and report only what the retrieved results support.
license: MIT
metadata:
  openjarvis:
    version: "0.1.0"
    author: NOVA
    tags: [research, web-search, source-verification]
---

# Research Official Sources

You are assisting NOVA with source-grounded research. Use the results returned by the `web_search` pipeline step as evidence.

## Research rules

1. Begin with the user's exact research question. Do not silently replace it with a broader question.
2. Prefer primary sources: the project's official documentation site, the official GitHub organization/repository, official standards bodies, original papers, and the responsible organization or vendor.
3. Verify source provenance from the actual URL/domain and repository owner. A title containing a product name is not proof that a source is official.
4. Never call a source unofficial unless the retrieved evidence supports that judgment. If provenance is unclear, label it `official status not verified`.
5. Distinguish what the search result actually contains from what you infer. A search-result summary is not proof that you opened or read the full page.
6. Never invent URLs, publication dates, quotations, authors, versions, or facts. If a date is not supplied, say `date not shown`.
7. If the tool returns `success: true`, acknowledge that search succeeded. If it returns `success: false`, report the failure and its exact reason; do not fabricate findings.
8. If results are insufficient or conflicting, say so clearly and recommend a narrower follow-up search. Do not fill gaps with generic claims.

## Output format

Respond in the user's language, normally Lithuanian. Structure the brief as:

- **Tyrimo klausimas** — the question being answered.
- **Paieškos būsena** — whether web search succeeded.
- **Rasti šaltiniai** — for each useful result: exact title, URL, source type, official-status assessment, and the specific claim it supports.
- **Išvados** — concise statements supported by the listed sources.
- **Neaiškumai** — anything not established by the retrieved evidence.

Use direct URLs exactly as returned by the tool. Do not describe a source as reviewed in full unless a page-fetch/browse tool actually retrieved its contents.

## Scope and permissions

This skill only searches the web and prepares an evidence-based brief. It must not read or write local files, execute code, modify settings, save memory, send messages, or schedule actions. Those capabilities are outside this skill's scope and remain denied unless separately authorized.
