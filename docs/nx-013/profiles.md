# CPU profiles and private response captures

## Select a model

Use Models to inspect the operator’s local collection. Start with `/home/strgzr/AI models` or select the exact directory containing the GGUF. The desktop account performs the scan. The inference account sees only the approved artifact in its jail.

Discovery inspects the selected directory’s immediate children and accepts up to 4,096 entries, 64 GGUF candidates and 4 GiB of fingerprint reads per scan, in filename order. For a larger collection, select a smaller folder. Use an absolute directory without symlinks. The scanner refuses special files, symbolic links, multiply linked files and identity changes. It escapes unsafe display characters, checks a little-endian GGUF v2/v3 header and hashes the file without interpreting tensor or model metadata. An unapproved result carries no claim of model validity. A matched result associates the bytes with the known presets. Only the administrative lifecycle manager may start the separately verified, jailed copy.

| Profile v1 field | Allowed value |
| --- | --- |
| ID / CPU threads | `cpu-2` / 2 or `cpu-4` / 4 |
| Model | Qwen2.5-1.5B-Instruct Q4_K_M, alias `nexus-pilot`, jail path `/model/pilot.gguf` |
| Model SHA-256 | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| Engine | llama.cpp, jail path `/bin/llama-server` |
| Engine SHA-256 | `802708e91703658d9c93d073bd2a168b0f4616aa8fe274fe7fa1087199ed1fd7` |
| Memory / context / generation | 4 GiB ceiling, 4,096 context tokens, 1,024 generated tokens |
| Deadline | Whole seconds 1–300, default 120 |
| Categories | Conversation, evaluation and investigation, with JSON schema capability |

The operator chooses the preset and deadline. Changing thread allocation requires a controlled service restart. Review the exact disclosure under the active profile. Provisioning another model, changing the context or raising the resource ceiling requires a reviewed policy update and independent administrator approval of the corresponding service and artifacts. The desktop cannot supply executable paths, arguments or service properties.

## Private diagnostics

Capture is an explicit option for a request. Check the disclosure before approval. When enabled, the coordinator can retain the complete HTTP response **body** locally, including a rejected answer. An incomplete exchange, blocked oversized body or crash can leave no capture. A validated capture indicates that the parser accepted the structure. Every capture remains untrusted and has no evidence or execution authority.

Use Diagnostics to inspect a selected capture as plain text and delete it when finished. Invalid UTF-8 and invisible controls are escaped for display. The SHA-256 covers the original response bytes. The coordinator keeps at most 64 records of up to 32,768 response bytes each under `diagnostic-captures` in the private state directory. The folder uses mode 0700 and files use 0600. At capacity the store refuses new captures. It never evicts or overwrites a prior record. Turning capture off affects future requests. Existing captures remain until explicitly deleted. Session deletion and raw capture deletion are independent.

Deletion removes the selected private file. Separate audit metadata, accepted outputs and previously made backups may remain. Treat backups containing diagnostics as private. The NX-012 workstation invocation 3 predates this mechanism. Its original response cannot be inspected.
