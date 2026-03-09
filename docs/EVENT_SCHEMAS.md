# Pipeline Event Schemas

ContractSaveAI emits lifecycle events to Redis streams:

- Stream name: `contract_events:{tenant_id}`
- Payload field: `event` (JSON)
- Retention: capped to ~10,000 records per tenant stream

## Event Types

1. `DocumentUploaded`
2. `TextExtracted`
3. `DocumentClassified`
4. `ContractMatched`
5. `ExtractionCompleted`
6. `IndexUpdated`
7. `ReviewRequired`

## Common Envelope

```json
{
  "event_id": "uuid",
  "event_type": "DocumentUploaded",
  "tenant_id": "uuid",
  "document_id": "uuid",
  "contract_id": "uuid|null",
  "occurred_at": "2026-02-22T12:00:00Z"
}
```

## Type-Specific Fields

- `DocumentUploaded`: `filename`, `file_hash`, `file_size`
- `TextExtracted`: `page_count`, `ocr_applied`, `char_count`
- `DocumentClassified`: `document_type`, `confidence`
- `ContractMatched`: `matched_contract_id`
- `ExtractionCompleted`: `extraction_run_id`, `status`, `confidence`, `model_name`, `prompt_version`
- `IndexUpdated`: `chunk_count`, `embedding_count`
- `ReviewRequired`: `review_type`, `priority`, `reason`

