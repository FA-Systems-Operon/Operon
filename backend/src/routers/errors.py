# AI contribution: 50% or more AI-generated

"""Map service errors to HTTP responses for the review and approve routes."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from src.approvals import ApprovalConflict, StaleInputsError
from src.review_edits import StaleReviewError


@contextmanager
def commit_or_http_error(db: Session) -> Iterator[None]:
    """Commit the action and its audit event together, or roll both back.

    Known failures become HTTP errors; anything else is re-raised after rollback.
    An artifact whose inputs went stale keeps its stale marking (it is committed)
    and still gets the 409.
    """
    try:
        yield
        db.commit()
    except LookupError as error:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error
    except StaleInputsError as error:
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except (ApprovalConflict, StaleReviewError) as error:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error
    except Exception:
        db.rollback()
        raise
