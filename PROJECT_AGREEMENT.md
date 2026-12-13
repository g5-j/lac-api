# LAC Discord Server Monitor — Project Agreement

## Goal
Build a Discord bot that monitors publicly available multiplayer server information for Los Angeles Crimes (LAC).

## Agreed investigation scope
The project may include:
- Analyze the game's IL2CPP metadata and native library structure.
- Inspect `libil2cpp.so` and `global-metadata.dat` supplied by the project owner.
- Recover class, method, field, and namespace names where possible.
- Investigate server-browser, multiplayer, and networking code paths.
- Observe publicly accessible network behavior and document relevant request methods, endpoints, and public parameters.
- Verify whether a stable, permitted source of public server data exists.
- Implement, test, and debug a Discord monitoring bot using that source.

## Reverse-engineering clarification
IL2CPP analysis and ordinary reverse engineering for understanding the game's public server-discovery behavior are within the intended project scope. Analysis does not imply that an endpoint exists or that the data can necessarily be monitored independently.

## Boundaries
The project does not include:
- Bypassing authentication or access controls.
- Extracting, publishing, or reusing private credentials, session tokens, or secrets.
- Exploiting vulnerabilities, disrupting services, or interfering with players.
- Circumventing rate limits or protections.

## Final deliverable
A working Discord bot that monitors publicly accessible LAC server information through a verified and permitted data source. If no suitable public source exists, document that limitation and identify a legitimate alternative.

## Continuation instructions
When resuming the project:
1. Read this file first.
2. Review the repository's current files, notes, and findings before repeating investigation.
3. Continue from the latest verified state.
4. Keep discoveries, tested endpoints, and unresolved questions documented in the repository.

**Commitment:** The assistant agreed to help investigate the IL2CPP structure and public server-discovery behavior, then help build the Discord monitor within the boundaries above. This is a project scope agreement, not a guarantee that a usable API will be found.
