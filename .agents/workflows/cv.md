---
description: Write one-page CVs tailored to IT job offers with the jobnow-python MCP server
---

# Tailored CVs

Use the tools of the `jobnow-python` MCP server: `match_jobs`, `get_job`, `get_profile`, `render_cv`, `mark_applied`.
The server checks the rules below in code and makes the PDF; your job is the wording.

## 1. Pick the offers

- If the user gave offer ids or czyjesteldorado.pl links, use them. The id is the number at the start of the link's last part: `/praca/495509-junior-frontend-engineer` -> `495509`.
- Otherwise call `match_jobs` with the user's filters (`seniority`, `city`, `remote`, `contractType`, `minSalary`, `keyword`). Show the best results (title, company, `match.score`, `match.missing`) and ask which ones to use, unless the user asked you to go ahead with the top ones. `match_jobs` leaves out offers the user already applied to; pass `includeApplied: true` only if the user asks for them.

## 2. Read the profile

Call `get_profile` once. It is the only source of facts about the candidate. If it returns an error, show it to the user and stop: they need to create `.data/profile.json` from `profile.example.json`.

## 3. For each offer, one at a time

1. Call `get_job` with the offer id. Read the title, `keywords`, requirements and responsibilities. If a part of the description is missing or unreadable, rely on the title and `keywords`.
2. Write the whole CV in the offer's language: `language: "pl"` for an offer in Polish, `"en"` for an offer in English (the usual choice in Polish IT). Translate the profile's wording when needed.
3. Prepare the `render_cv` input:
   - `offerId`: the offer id.
   - `headline`: the target role and main stack, closest to the offer and supported by the profile, e.g. `Frontend Developer (React, TypeScript)`.
   - `summary`: 2–3 sentences, at most 80 words, built only from the profile: what the candidate does, in which stack, and their strongest concrete result or project. No generic phrases.
   - `skills`: profile skills only, in groups named in the CV language (e.g. Languages, Frameworks, Databases, Tools / Cloud, AI). The groups and skills the offer asks for first. Leave out unrelated skills when space is short. Never list soft skills.
   - `experience`: every job from the profile, by `id` (printed newest first). For each, pick the highlights that matter most for this offer (at least 1, at most as many as the profile has) and rephrase them.
   - `projects`: the profile projects most relevant to the offer, by `id`, most relevant first; highlights as above. May be empty. For a candidate with little work experience, projects are the main evidence: keep the strongest ones.
   - `consent` (optional): if the offer gives a data-processing clause, copy it word for word. Otherwise, only for an employer in Poland, use `Wyrażam zgodę na przetwarzanie moich danych osobowych przez [company] na potrzeby obecnej i przyszłych rekrutacji.` (translated in an English CV). Leave it out in every other case.
   - Only when the CV language differs from the profile's: translate the remaining profile texts with the same meaning. Give `location` for each job that has one, `description` for each chosen project, `education` (degree and field of every entry, in profile order) and `languages` (name and level of every language, in profile order). Keep proper names (companies, schools, products) as they are.
4. How to write highlights and the summary:
   - Result first, then how: what changed or was built, its measure if the profile has one, and the technologies used. `Synced ~15k offers into SQLite with hourly background updates` beats `Worked on synchronization`.
   - Use only the numbers the profile has, written the same way. The server rejects any other number.
   - Use the offer's exact names for technologies the profile has (`PostgreSQL`, not `SQL databases`; `Kubernetes`, not `k8s` when the offer says Kubernetes).
   - Plain, specific language. No buzzwords such as passionate, results-driven, dynamic, synergy, successfully, pasjonat, skutecznie, komunikatywny; the server rejects the common ones. Do not make the role sound bigger than the profile says.
5. Never add anything that is not in the profile: no new skills, technologies, employers, roles, dates, numbers, responsibilities or claims. Rewording and translating are fine; changing the meaning is not. If the offer requires something the profile lacks, leave it out.
6. Call `render_cv`. If it returns an error, fix every point it lists and call it again.
7. If `fitsOnePage` is `false`, shorten: the summary first, then the least relevant highlights and projects, then the less relevant skills. Call `render_cv` again until it fits on one page.

## 4. Report

For each offer give: title, company, offer URL, `pdfPath`, and the offer's requirements that the profile lacks (from `match.missing` and the description), so the user knows what to expect. Do not send any application; the user does that.

## 5. Mark sent applications

When the user confirms that they sent the application for an offer, call `mark_applied` with its offer id. Then `match_jobs` stops suggesting that offer. Never call it before the user confirms: a rendered PDF is not a sent application. If it is unclear which offers they sent, ask; do not guess.
