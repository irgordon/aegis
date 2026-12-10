# AEGIS
# Trust Boundaries v1.1

## Purpose

This document defines where trust begins, where it ends, and what each component is allowed to assume.

AEGIS treats trust as explicit and limited.

## Boundary Overview

AEGIS separates the following zones:

1. AI Model
2. Orchestrator
3. Gateway
4. Policy Engine
5. Security Wrappers
6. State Store
7. Audit Store
8. External Systems

## AI Model Boundary

The AI model generates reasoning and proposed actions.

Trusted for natural language reasoning, tool selection suggestions, and plan generation.

Not trusted for authorization, credential handling, approval, audit, replay integrity, or policy decisions.

## Orchestrator Boundary

The orchestrator manages agent workflow.

Trusted for submitting structured tool requests, persisting workflow context when required, and resuming after approval according to contract.

Not trusted for deciding authorization, bypassing gateway, holding credentials, modifying audit records, or rewriting approved actions during replay.

## Gateway Boundary

The gateway coordinates execution.

Trusted for validating requests, invoking policy, invoking wrappers, generating responses, coordinating audit, and preserving execution identity.

The gateway must not silently trust orchestrator state.

## Policy Engine Boundary

The policy engine evaluates decisions.

Trusted for deterministic allow, deny, or pending decisions.

Not permitted to execute tools, write audit records, mutate state, or inject credentials.

Policy evaluation is side-effect free.

## Security Wrapper Boundary

Wrappers enforce decisions.

Trusted for scoped credential injection, permission isolation, approval verification, and environment control.

Not trusted for inventing policy, bypassing policy engine, or granting broad permissions.

## State Store Boundary

The state store preserves execution state.

Trusted for pending state, terminal state, replay metadata, and idempotency state.

State must be validated before use.

## Audit Store Boundary

The audit store preserves evidence.

Agents and orchestrators must not modify audit records.

## External System Boundary

External systems are systems of action.

Examples include cloud providers, databases, GitHub, Jira, email, Kubernetes, and Slack.

AEGIS assumes external systems may fail, return unexpected data, or have separate permissions.

## Credential Boundary

Credentials must not cross into prompts, model context, orchestrator memory, normal logs, or tool responses.

Credentials may enter only the constrained execution environment created by wrappers.


## Recovery Boundary

Recovery is owned, not shared.

- Gateway owns T0 recovery within policy budget.
- Policy engine owns tier assignment and budget limits.
- Orchestrator owns persistence, exact replay, and suspension on deadline.
- Human owns T2 decisions.

No component may escalate a T0 failure to a human. No component may assign itself a higher tier.

## Escalation Boundary

Escalation crosses into the human domain only as a complete contract. It must carry trigger, evidence, decision, options, recommendation, impact, reversibility, default action, and deadline.

A log dump, a raw error, or a request to choose between retry and abort when neither is a real decision does not cross this boundary as a valid escalation.

## Authority Boundary

Authority tiers are policy data. Tier changes are governance changes. A runtime component must not widen authority by reinterpreting a tier, by treating a deadline as approval, or by treating a blocked operation as pending.

## Approval Boundary

Human approval must cross into AEGIS as a structured, verifiable decision.

Approval is not a chat message. Approval is a bound authorization record. A deadline that passes without such a record is not approval.

## Policy Boundary

Policy enters runtime only as an immutable bundle.

Live registry state is outside the runtime authorization boundary.

## Boundary Violation Examples

Invalid designs include model-held API tokens, direct orchestrator production API calls, wrapper-defined policy truth, executable policy files, audit stored only in process logs, generic approval, deadline treated as approval, T0 failure escalated to a human, blocked operation presented as a choice, and replay that asks the model to regenerate action.

## Final Rule

Every trust boundary should answer what is trusted, what is not trusted, what crosses the boundary, how crossing is verified, and what happens when verification fails.
