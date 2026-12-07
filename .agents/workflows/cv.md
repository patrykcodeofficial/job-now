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
2. Write the whole CV in the offer's language: `language: "pl"` for an offer in Polish, `"en"` for an offer in English. Translate the profile's wording when needed.
3. Prepare the `render_cv` input:
   - `offerId`: the offer id.
   - `headline`: the job title closest to the offer that the profile supports, e.g. `Frontend Developer (React, TypeScript)`.
   - `summary`: 2–3 sentences rewritten for this offer, built only from the profile's summary, experience and projects.
   - `skills`: profile skills only, spelled as in the profile. The ones the offer asks for first, then other relevant ones. Leave out unrelated skills when space is short.
   - `experience`: every job from the profile, by `id`. For each, pick the highlights that matter most for this offer (at least 1, at most as many as the profile has) and rephrase them in the offer's vocabulary.
   - `projects`: the profile projects most relevant to the offer, by `id`, most relevant first; highlights as above. May be empty.
   - Only when the CV language differs from the profile's: translate the remaining profile texts with the same meaning. Give `location` for each job that has one, `description` for each chosen project, `education` (degree and field of every entry, in profile order) and `languages` (name and level of every language, in profile order). Keep proper names (companies, schools, products) as they are.
4. Never add anything that is not in the profile: no new skills, technologies, employers, roles, dates, numbers, responsibilities or claims. Rewording and translating are fine; changing the meaning is not. If the offer requires something the profile lacks, leave it out.
5. Call `render_cv`. If it returns an error, fix every point it lists and call it again.
6. If `fitsOnePage` is `false`, shorten: the summary first, then the least relevant highlights and projects, then the less relevant skills. Call `render_cv` again until it fits on one page.

## 4. Report

For each offer give: title, company, offer URL, `pdfPath`, and the offer's requirements that the profile lacks (from `match.missing` and the description), so the user knows what to expect. Do not send any application; the user does that.

## 5. Mark sent applications

When the user confirms that they sent the application for an offer, call `mark_applied` with its offer id. Then `match_jobs` stops suggesting that offer. Never call it before the user confirms: a rendered PDF is not a sent application. If it is unclear which offers they sent, ask; do not guess.
