from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from src.schemas.author import CreateAuthorSagaInput, CreateAuthorSagaResult



@workflow.defn
class CreateAuthorWorkflow:
    @workflow.run
    async def run(self, inp: CreateAuthorSagaInput) -> CreateAuthorSagaResult:
        author_id = await workflow.execute_activity(
            "create_author",
            inp,
            result_type=str,
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(maximum_attempts=3)
        )

        try:
            if inp.has_biography:
                await workflow.execute_activity(
                    "create_biography",
                    args=[author_id, inp],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=RetryPolicy(
                        maximum_attempts=3,
                        non_retryable_error_types=["BiographyBadResponseError"]
                    ),
                )
        except ActivityError:
            await workflow.execute_activity(
                "delete_biography",
                author_id,
                start_to_close_timeout=timedelta(seconds=30),
            )
            await workflow.execute_activity(
                "delete_author",
                args=[author_id, inp.request_id],
                start_to_close_timeout=timedelta(seconds=30),
            )
            raise

        return CreateAuthorSagaResult(author_id=author_id, biography_created=inp.has_biography)