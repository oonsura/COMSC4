from django.contrib import admin
from .models import (
    User, UserProfile, UserSession, SystemSetting, LabRoomLayout, Classroom,
    LessonContent, LessonAccessLog, AIQuiz, AIQuizQuestion, AIQuizAttempt,
    LearningActivity, ActivitySubmission, ActivityInteractiveState, AttendanceSession, AttendanceRecord,
    ScoreRule, ScoreLog, SortingActivity, SortingScore,
    BingoRoom, BingoCard, BingoDrawnNumber, BingoWinner,
    LottoSession, LottoResult,
    HomeroomProfileField, HomeroomStudentProfile,
    HomeroomWaitlistDuty, HomeroomWaitlistEntry, HomeroomPositionHolder,
    HomeroomPoll, HomeroomPollOption, HomeroomPollVote,
    HomeroomHolidayType, HomeroomHoliday, HomeroomWorkingWeekend,
    HomeroomDutyGroup, HomeroomDutyGroupMember, HomeroomDutyMonthConfig, HomeroomDutyAssignment,
    HomeroomWorkGroupSet, HomeroomWorkGroup, HomeroomWorkGroupMember,
    HomeroomBankAccount, HomeroomFinanceEntry,
    HomeroomTask, HomeroomTaskStatus, HomeroomAdvisor,
    HomeroomFeeCollection, HomeroomFeePayment, HomeroomAuditLog,
    HomeroomPhotoSubmission, HomeroomAnnouncement,
    HomeroomGradeConfig, HomeroomGradeSubject, HomeroomStudentSubjectScore, HomeroomStudentTermGPA,
    HomeroomPersonalityConfig, HomeroomPersonalityResponse,
)

admin.site.register(User)
admin.site.register(UserProfile)
admin.site.register(UserSession)
admin.site.register(SystemSetting)
admin.site.register(LabRoomLayout)
admin.site.register(Classroom)
admin.site.register(LessonContent)
admin.site.register(LessonAccessLog)
admin.site.register(AIQuiz)
admin.site.register(AIQuizQuestion)
admin.site.register(AIQuizAttempt)
admin.site.register(LearningActivity)
admin.site.register(ActivitySubmission)
admin.site.register(ActivityInteractiveState)
admin.site.register(AttendanceSession)
admin.site.register(AttendanceRecord)
admin.site.register(ScoreRule)
admin.site.register(ScoreLog)
admin.site.register(SortingActivity)
admin.site.register(SortingScore)
admin.site.register(BingoRoom)
admin.site.register(BingoCard)
admin.site.register(BingoDrawnNumber)
admin.site.register(BingoWinner)
admin.site.register(LottoSession)
admin.site.register(LottoResult)


@admin.register(HomeroomFinanceEntry)
class HomeroomFinanceEntryAdmin(admin.ModelAdmin):
    list_display = ('entry_date', 'account', 'description', 'income', 'expense', 'created_by')
    list_filter = ('account__academic_year', 'account__room_code', 'account__account_type')
    search_fields = ('description', 'note')


@admin.register(HomeroomAuditLog)
class HomeroomAuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'academic_year', 'room_code', 'module', 'action', 'summary', 'actor')
    list_filter = ('academic_year', 'room_code', 'module')
    search_fields = ('summary', 'detail', 'action')


@admin.register(HomeroomWaitlistEntry)
class HomeroomWaitlistEntryAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'room_code', 'student', 'source_type', 'reason', 'is_resolved')
    list_filter = ('academic_year', 'room_code', 'source_type', 'is_resolved')
    search_fields = ('student__student_id', 'student__first_name', 'student__last_name', 'reason')


@admin.register(HomeroomAnnouncement)
class HomeroomAnnouncementAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'room_code', 'title', 'badge_color', 'is_pinned', 'is_active', 'expires_at')
    list_filter = ('academic_year', 'room_code', 'badge_color', 'is_pinned', 'is_active')
    search_fields = ('title', 'body')


@admin.register(HomeroomPhotoSubmission)
class HomeroomPhotoSubmissionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'room_code', 'student', 'status', 'reason', 'reviewed_by')
    list_filter = ('academic_year', 'room_code', 'status')
    search_fields = ('student__student_id', 'student__first_name', 'reason')


for _hr_model in (
    HomeroomProfileField,
    HomeroomStudentProfile,
    HomeroomWaitlistDuty,
    HomeroomPositionHolder,
    HomeroomPoll,
    HomeroomPollOption,
    HomeroomPollVote,
    HomeroomHolidayType,
    HomeroomHoliday,
    HomeroomWorkingWeekend,
    HomeroomDutyGroup,
    HomeroomDutyGroupMember,
    HomeroomDutyMonthConfig,
    HomeroomDutyAssignment,
    HomeroomWorkGroupSet,
    HomeroomWorkGroup,
    HomeroomWorkGroupMember,
    HomeroomBankAccount,
    HomeroomTask,
    HomeroomTaskStatus,
    HomeroomAdvisor,
    HomeroomFeeCollection,
    HomeroomFeePayment,
    HomeroomGradeConfig,
    HomeroomGradeSubject,
    HomeroomStudentSubjectScore,
    HomeroomStudentTermGPA,
    HomeroomPersonalityConfig,
    HomeroomPersonalityResponse,
):
    admin.site.register(_hr_model)
