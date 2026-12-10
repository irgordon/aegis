# AEGIS
# API Specification v1.1

## Purpose

This document defines the baseline API contract for AEGIS.

The API is the boundary between AI orchestrators and governed execution.

## Protocol

Initial reference protocol:

- HTTP
- JSON
- versioned endpoint path

Future transports may exist if they preserve the same semantics.

## Endpoint

POST /v1/tool/execute

Evaluates a tool execution request and returns an execution decision or result.

## ToolCallRequest

Required fields:

- run_id
- agent_id
- task_id
- action_id
- tool
- params

Recommended fields:

- execution_id
- attempt_number
- replay_token
- environment
- idempotency_key

**Amendment (2026-12-08, ADR-0010):** A task scope is never a field of ToolCallRequest. Task scope is a human-issued authority input (ADR-0010) supplied to the policy engine alongside the request and bound into the resulting decision by `task_scope_id`; the request's own fields, exactly as received, determine the decision's `request_fingerprint`. A caller must not embed scope, approval, or path authority inside `params` — such data is request content, not authority, and grants nothing.

## Example Request

```json
{
  "run_id": "run-123",
  "agent_id": "agent-01",
  "task_id": "task-456",
  "action_id": "action-789",
  "tool": "email.send_external",
  "params": {
    "to": "user@example.com",
    "subject": "Review"
  }
}
```

## ToolCallResponse

Required fields:

- status
- exit_code

Optional fields:

- result
- reason
- execution_id
- approval_id
- policy_provenance
- audit_event_id

## Status Values

Allowed status values:

- ok
- denied
- pending
- failed
- blocked

## Exit Codes

- 0: ok
- 1: denied
- 2: pending
- 3: failed
- 4: blocked

## HTTP Status Mapping

- 200: request evaluated successfully
- 202: pending approval
- 400: malformed request
- 401: unauthenticated caller
- 403: unauthorized caller
- 409: duplicate or conflicting execution state
- 500: internal failure

A policy denial may still return HTTP 200 because the gateway successfully evaluated the request.

## Pending Response and Escalation Contract

A pending response must include status pending, exit_code 2, approval_id, reason, and an escalation object.

The escalation object must contain:

- trigger
- evidence
- decision
- options
- recommendation
- impact
- reversibility
- default_action
- deadline

Default action must be stated in advance. For T2, the default is suspend and preserve state, not deny. A deadline that passes without explicit approval is not approval.

The orchestrator must persist state and stop active execution.

## Blocked Response

A blocked response must include status blocked, exit_code 4, reason, authority tier, recovery budget state, and evidence reference.

Blocked means recovery budget is exhausted and no meaningful human decision exists. The orchestrator must preserve state, preserve evidence, and stop the affected operation. It must not retry automatically and must not present a manufactured choice.

A policy denial may still return HTTP 200 because the gateway successfully evaluated the request. A blocked response also returns HTTP 200 for the same reason. It is an evaluated outcome, not a transport failure.

## Denied Response

A denied response must include status denied, exit_code 1, and reason.

Denied actions must not execute.

## Failed Response

A failed response indicates gateway or wrapper failure. Failed is distinct from blocked and from denied. Failed means the execution attempt did not complete. Blocked means budget is exhausted and no decision exists. Denied means policy refused the action.

Failures must not become permission.

## Error Model

Errors should be explicit and structured.

Each error should include code, reason, retryable where applicable, authority tier where applicable, recovery budget state where applicable, and audit_event_id where applicable. Retryable must be false for non idempotent operations with unknown completion status.

## Compatibility

API changes must preserve compatibility where practical.

Breaking changes require version increment, migration notes, schema update, and documentation update.

## Final Rule

The API must make safe behavior easy and unsafe behavior impossible by default.
