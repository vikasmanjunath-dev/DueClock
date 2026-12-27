# DueClock documentation

| Document | For | Notes |
|---|---|---|
| [Owner_Guide.md](Owner_Guide.md) | business owner, accountant | using the web screen |
| [Connector_Guide.md](Connector_Guide.md) | installer of the Tally connector | includes what is verified on real Tally |
| [Statutory_Rules.md](Statutory_Rules.md) | reviewers, developers | rules, flags, open questions |
| [Rules_Index.md](Rules_Index.md) | reviewers, developers | each rule with its code and tests (generated) |
| [Connector_SDK.md](Connector_SDK.md) | developers | write a connector for any accounting system |
| [Reviewer_Brief.md](Reviewer_Brief.md) | reviewing CA or lawyer | each open question with sources and rupee effect (a draft, nothing approved) |
| [Translation_Approval.md](Translation_Approval.md) | Hindi and Kannada speaker | line-by-line approval sheet |
| [Reviewer_Guide.md](Reviewer_Guide.md) | statutory, rates and language reviewers | how sign-offs enter the system |
| [Integration_Guide.md](Integration_Guide.md) | integrators | webhooks, SDKs, sandbox, limits |
| [Architecture.md](Architecture.md) | developers | parts, data flow, design rules, gaps |
| [Data_Model.md](Data_Model.md) | developers | generated from the schema |
| [Design_System.md](Design_System.md) | developers | UI tokens and rules; open UI work in [UI_Tasks.md](UI_Tasks.md); audit findings in [Audit_Tasks.md](Audit_Tasks.md) |
| [design-brief.md](design-brief.md) | developers, owner | design intent, decisions, exceptions; audit in [vibe-audit.md](vibe-audit.md), checks in [UI_Report.md](UI_Report.md), dependency licences in [licences.md](licences.md), wording rules in [content-rules.md](content-rules.md), parts in [component-catalogue.md](component-catalogue.md), screens in [wireframes/](wireframes/README.md) |
| [API_Reference.md](API_Reference.md) | integrators | generated from the running app |
| [CLI_and_Config.md](CLI_and_Config.md) | operators | generated: commands and environment variables |
| [Webhook_Events.md](Webhook_Events.md) | integrators | generated: events and their fields |
| [Operations_Runbook.md](Operations_Runbook.md) | operators | routine tasks, probes, incidents |
| [Security.md](Security.md) | operators, reviewers | controls and known gaps |
| [Testing.md](Testing.md) | developers | layers, commands, results, gaps |
| `../deploy/README_DEPLOY.md` | operators | per-host deploy steps |
| `../packaging/windows/` | installer builders | build, smoke test, Tally check runbook |
| `../blueprint/20_Product_Roadmap_Tracker.xlsx` | everyone | feature backlog, pending items, risks |
| `../CHANGELOG.md`, `../README_CORE.md` | developers | history; module-level notes |

Regenerate the generated pages with `python scripts/make_docs.py`.
