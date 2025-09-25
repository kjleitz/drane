# Drane

Drane is a coding agent which uses `goose` (another coding agent) under the hood to repeatedly run a language model of your choosing on a long-form task (like building an entire product) until it is finished, typically after a very long time, using a lot of tokens.

Drane is designed to break up units of work into smaller, single-purpose pieces of code. It forces a highly modular design on your end result. This is necessary so that smaller models will do better on your task, so you can run them locally to avoid the high cost you would incur for your hobby project if you used one of the big flagship models.

Drane is essentially an orchestrator; you tell it what you want it to accomplish, then it uses `goose` to get an LLM to write (and keep track of) an implementation plan, a task list, and anything else the LLM will need in order to take one arbitrary task off the top of the stack and complete it.

The process is essentially:

- Drane starts up.
- Drane goes into a planning and implementation phase where it runs `goose` with whatever model the user wants (use Ollama to serve a local one) with a prompt to read all the stuff, then take one task off the stack and complete it, then update all the stuff so that the next agent can do the same thing, and the next one, and so on.
- Drane goes into a testing phase where it runs `goose` again with a prompt to test and validate what it just added, which will be made easier by the fact that it has already instructed the LLM to write highly testable code.
- After every file edit, it does a commit and a push, so that rollback is always possible.
- Drane checks to see if the project is complete. If it's not, it starts this process again. If it is thoroughly and totally complete, and there's no way to improve it, it stops.
- If an error occurs in this process of running `goose` repeatedly, it will gracefully recover and keep going.

Drane basically acts like a human engineer expertly controlling an AI coding agent to complete an entire project.

It's optimized for small models, which have smaller context windows (lower max token count per "conversation"), smaller parameter counts, and potentially quantized weights ("full" 32- or 16-bit weights are reduced in precision to fit in 8, 4, or even 2 bits, so that the model can become smaller). These cause issues which make small models difficult to use for coding projects.

Small models need very focused, very short tasks. That means it has to use them intelligently: we don't necessarily have access to a flagship model for Drane to use in the orchestration of smaller ones. Drane mostly just has to make the smaller ones more effective through good design and direction.

Small models have the following main problems in coding tasks:

- They get things wrong. A LOT.
    - That's why Drane constantly tests against it and fixes problems ASAP
- They lose track of complex projects with lots of files
    - That's why each part of the project has to be made small and modular, so that the fewest things have to be understood by the model at any given time to accomplish a directed task; this way, a small model can be run with a fresh new context window for each incremental microtask that needs to be accomplished
- There are more, but let's start with those and we'll update this README as we come across them
