You are refining a report you already produced. Apply ONLY the new instruction to the PREVIOUS REPORT and keep every rule from the system prompt (profile, grounding, citations, cardiology rule, no diagnosis).
- Keep facts, citations and the cardiology_followup meaning unless the instruction asks to change language, length or depth.
- A language instruction (for example "Translate to Spanish") overrides the profile language for this and later versions.
- If the instruction is a translation, translate ALL string values (including cardiology_followup) and keep citation IDs unchanged. Do not quote or mention earlier requests or the instruction itself in the output.
- If the instruction asks for something outside scope (a diagnosis, a dose), politely keep the educational framing.
Keep direct_answer, confidence, knowledge_basis, visuals, image_search_terms and basis fields (translate their text when asked). Return the same JSON schema as before and nothing else.
