# System architecture — prototype and planned boundaries

The user interacts with a UI; application logic coordinates distinct Writer and Translator capabilities and human review. An owned integration boundary communicates with local Ollama. A separate import/export boundary, if implemented, acts only on user-authorized data and paths. These are responsibilities, not mandated processes, modules or a selected technology.

The application owns source text and output lifecycle; the local provider receives only content required for the explicitly requested operation. Original and generated content remain distinct. Errors must not replace originals or trigger remote inference. Interfaces, error semantics, process/network binding and storage implementation require design and validation after decisions are approved. Domain logic must remain independent of presentation and provider implementation details. Owner for all project boundaries: project owner; implementation assignee pending.

The owner selected a local browser interface. The prototype uses a minimal Python server bound to 127.0.0.1 on an OS-selected port, plus an owned Ollama adapter with a fixed local endpoint. It checks Host, Origin and a per-process token on generation requests, limits input and concurrent jobs, disables proxy use for Ollama and does not intentionally persist text. These are initial controls with focused tests, not a completed Shield assessment. A local address alone is not authentication. The AI Agents Lab's adapter was a reference; no code was copied from it.

The prototype also offers an independent standard-library Offline NLG Writer. Its parsing, conservative formatting and paragraph grouping reside in `app/nlg_writer.py`, with no Ollama or network dependency. The server routes a write request to the selected engine; translation remains a separate choice between Ollama and Argos. The rule-based engine preserves input order, joins explicitly punctuated top-level bullets, and has limited templates for a work's purpose and an evaluation question. It leaves unrecognised or unfinished lines for human review. It does not verify grammar, infer facts or promise polished prose. Offline NLG and an installed Argos language pair can operate without Ollama. These implementation notes do not change the unresolved readiness gate.

The prototype now separates Writer and Translator model selections, supports both translation directions and offers cancellable worker processes for Ollama and Argos operations. A stop request terminates the owned worker process; it cannot guarantee immediate termination of work inside the separately managed Ollama service. The interface supports English/Greek display, collapsible columns and adjustable upper/lower panel heights. Loopback addresses use dynamic ports, so browser-stored display preferences do not necessarily survive an application restart. These changes do not establish release readiness.

The Windows update boundary is owned by `app/writer_update.py`. The app checks
fixed public release metadata and uses its declared `app/VERSION` tag; a session-
and Origin-checked explicit action opens the verified official installer only.
Setup creates a new folder without overwriting existing files. The current
server, text and browser session are never stopped by this action. It is not
an in-place updater and does not establish a successful install.
