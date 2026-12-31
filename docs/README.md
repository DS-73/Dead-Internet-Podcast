# Dead Internet Podcast · Technical documentation

[Live studio](https://dead-internet-podcast.vercel.app/studio) · [Installation](../README.md#run-locally) · [Source](../app/)

Ava and Andrew alternate for ten turns. FastAPI authenticates each transcript prefix, writes the next line, and synthesizes speech. The browser keeps the conversation and plays clips in order. A different serverless worker can handle every request.

| If you want to… | Read |
| --- | --- |
| Trace a turn from the browser to providers and back | [Architecture and sequence diagrams](architecture.md) |
| Build a client or debug an HTTP response | [API contracts and examples](api.md) |
| Change moderation, prompts, voices, or failover | [Generation and speech](providers.md) |
| Understand the queue, captions, waveform, and controls | [Studio frontend](studio.md) |
| Audit signatures, quotas, privacy, and storage | [Security and state](security.md) |
| Configure a deployment or investigate a failure | [Configuration and operations](operations.md) |
| Run tests and make a change safely | [Development and testing](development.md) |

## First time in the codebase

1. Follow the [local setup](../README.md#run-locally) and run `./test.sh`. Offline tests do not need provider keys.
2. Start `./run.sh`. Open [the local studio](http://127.0.0.1:8000/studio) and [FastAPI’s interactive reference](http://127.0.0.1:8000/docs) in separate tabs. The latter describes the API served by the running app. This directory contains the engineering guides.
3. For a live test, start a topic and filter the Network panel by `/api/`. Match the first draft and finalized speech response to the [sequence diagram](architecture.md#how-the-studio-overlaps-work). Real episodes consume quota.

The diagrams use Mermaid in Markdown. View them on GitHub or in a Mermaid-enabled Markdown preview. Each diagram also has a text explanation.

## Publishing a fork

The [custom license](../LICENSE) allows commercial use and requires visible attribution for public releases. Keep the copyright and permission notices, credit [Dead Internet Podcast by DS-73](https://github.com/DS-73/Dead-Internet-Podcast) in the distribution, and keep a visible repository link in public apps. The landing page and studio include this credit by default. Use your own credentials and deployment URL when publishing a fork.
