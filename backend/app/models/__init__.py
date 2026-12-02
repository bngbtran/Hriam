"""Nạp mọi model để Alembic và metadata thấy đủ bảng."""
from .account import (  # noqa: F401
                      IdempotencyKey,
                      Permission,
                      RefreshSession,
                      Role,
                      RolePermission,
                      User,
                      UserPhoneRestriction,
                      UserRole,
)
from .community import (  # noqa: F401
                      AdminAuditLog,
                      ContentReport,
                      ContributionSubmission,
                      ForumComment,
                      ForumPost,
                      ModerationAction,
                      ModerationCase,
                      Notification,
                      TranslationFeedback,
                      TranslationRecord,
                      UserAppeal,
                      UserStrikeEvent,
)
from .lexicon import (  # noqa: F401
                      CorpusExample,
                      DatasetRelease,
                      DatasetReleaseItem,
                      Dialect,
                      LexicalEntry,
                      LexicalForm,
                      LexicalSense,
                      License,
                      OrthographyProfile,
                      PhraseComponent,
                      SenseExample,
                      Source,
                      TranslationCorpus,
)
from .speech import AudioClip, Review, Suggestion  # noqa: F401
