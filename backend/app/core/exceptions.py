class OTPTooManyAttemptsError(ValueError):
	pass


class OTPVerificationBusyError(Exception):
	"""同じ OTP の検証が並行して行われており、行ロックの待ち時間が上限を超えた"""

	def __init__(self, message: str = "同じ認証コードの確認が同時に行われています。しばらく待ってから再度お試しください。") -> None:
		super().__init__(message)


class RegistrationNotEligibleError(Exception):
	"""入会資格（pre_member かつ入会費支払済み）を満たさない"""
	pass


class StudentEmailNotVerifiedError(Exception):
	"""本入会で保存する学生番号の大学メールを、OTP で認証していない（#360）"""
	pass


class StudentNumberTakenError(Exception):
	"""ほかの人が登録している学生番号を登録しようとした（#366）"""

	def __init__(self, message: str = "この学生番号は、別のアカウントで登録されています") -> None:
		super().__init__(message)


class StudentNumberBeforeEntranceError(Exception):
	"""登録済みの人が、入学年度がまだ始まっていない学生番号に変えようとした（#359）"""

	def __init__(self, message: str = "入学する年度が始まる 4 月より前に、新しい学生番号は登録できません") -> None:
		super().__init__(message)


class MembershipAssignmentError(ValueError):
	"""管理画面の割当の保存で、会員種別として成り立たない状態になる（#251）

	レスポンスの detail には response_detail（固定文言に Discord ID と種別名を埋めたもの）を使う。
	"""

	PARTIAL = "partial"
	EXCLUSIVE = "exclusive"
	# sub垢 を新しく付けるときの、本アカウント（持ち主）の条件（#364）
	OWNER_REQUIRED = "owner_required"
	OWNER_NOT_ELIGIBLE = "owner_not_eligible"
	OWNER_LIMIT_REACHED = "owner_limit_reached"
	HAS_MEMBER_RECORDS = "has_member_records"
	# 統合で使わなくなったアカウントに、種別のロールを付けようとした（#429）
	FORMER_ACCOUNT = "former_account"

	_FIXED_DETAILS: dict[str, str] = {
		OWNER_REQUIRED: "sub垢 を付けるには、持ち主を指定してください",
		OWNER_NOT_ELIGIBLE: "サブアカウントの持ち主にできるのは、member か OB/OG の人だけです",
		OWNER_LIMIT_REACHED: "持ち主のサブアカウントの数が上限に達しています",
		HAS_MEMBER_RECORDS: "支払いの記録か学生情報があるため、サブアカウントにできません",
		FORMER_ACCOUNT: "別のアカウントに統合した、前のアカウントです。会員種別のロールは付けられません",
	}

	def __init__(self, reason: str, discord_id: str, membership_types: tuple[str, ...]) -> None:
		self.reason = reason
		self.discord_id = discord_id
		self.membership_types = membership_types
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		if self.reason in self._FIXED_DETAILS:
			return f"{self.discord_id}: {self._FIXED_DETAILS[self.reason]}"
		names = " と ".join(f"'{t}'" for t in self.membership_types)
		if self.reason == self.PARTIAL:
			return f"{self.discord_id}: 会員種別 {names} のロールは、すべて付けるか、すべて外してください"
		return f"{self.discord_id}: 会員種別 {names} のロールを同時に付けることはできません"


class ProtectedRoleAssignmentError(Exception):
	"""Discord で直接付け外しするロール（Bot より上のロール・managed ロール）の割当を変更しようとした（#251）

	レスポンスの detail には response_detail（固定文言にロール ID を埋めたもの）を使う。
	"""

	def __init__(self, role_id: str) -> None:
		self.role_id = role_id
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		return f"ロール {self.role_id} は Discord で直接付け外しするロールのため、割当を変更できません"


class RoleAssignmentChangeConflictError(ValueError):
	"""割当の差分保存で、同じメンバーを同じロールの追加と削除の両方に指定した（#228）

	レスポンスの detail には response_detail（固定文言にロール ID と Discord ID を埋めたもの）を使う。
	"""

	def __init__(self, role_id: str, discord_id: str) -> None:
		self.role_id = role_id
		self.discord_id = discord_id
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		return f"ロール {self.role_id} で、{self.discord_id} を追加と削除の両方に指定しています"


class RoleLimitExceededError(Exception):
	"""保存するとマニフェストのロール数が上限を超える（#235）

	レスポンスの detail には response_detail（固定文言に上限の値を埋めたもの）を使い、detail.code は CODE にする
	（self-create と manifest API で共通。画面は detail.code で文言を出し分ける）。
	"""

	CODE = "role_limit_exceeded"

	def __init__(self, limit: int) -> None:
		self.limit = limit
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		return f"追加するとロール数が上限（{self.limit} 個）を超えるため、ロールを追加できません"


class SubAccountError(Exception):
	"""サブアカウントの招待・登録の条件を満たさない（#339）

	レスポンスの detail には code と response_detail（固定文言）を使う。画面は code で文言を出し分ける。
	"""

	ISSUER_NOT_ELIGIBLE = "issuer_not_eligible"
	LIMIT_REACHED = "limit_reached"
	INVITE_NOT_FOUND = "invite_not_found"
	INVITE_USED = "invite_used"
	INVITE_EXPIRED = "invite_expired"
	SELF_INVITE = "self_invite"
	ALREADY_MEMBER = "already_member"
	ALREADY_SUB_ACCOUNT = "already_sub_account"
	HAS_MEMBER_RECORDS = "has_member_records"
	# sub垢 のロール ID（SUB_USER_ROLE_IDS）が未設定（#419）
	NOT_CONFIGURED = "not_configured"

	_RESPONSES: dict[str, tuple[int, str]] = {
		ISSUER_NOT_ELIGIBLE: (403, "サブアカウントを招待できるのは member と OB/OG だけです"),
		LIMIT_REACHED: (409, "紐づけられるサブアカウントの数の上限に達しています"),
		INVITE_NOT_FOUND: (404, "招待が見つかりません"),
		INVITE_USED: (409, "この招待は使用済みです"),
		INVITE_EXPIRED: (410, "この招待は期限が切れています"),
		SELF_INVITE: (409, "招待を発行した本人は、サブアカウントとして登録できません"),
		ALREADY_MEMBER: (409, "会員のアカウントは、サブアカウントとして登録できません"),
		ALREADY_SUB_ACCOUNT: (409, "すでにサブアカウントとして登録されています"),
		HAS_MEMBER_RECORDS: (409, "支払いの記録か学生情報があるため、サブアカウントとして登録できません"),
		NOT_CONFIGURED: (503, "サブアカウントの登録に必要な設定が足りません"),
	}

	def __init__(self, code: str) -> None:
		self.code = code
		self.status_code, self.response_detail = self._RESPONSES[code]
		super().__init__(self.response_detail)


class PaymentRecordError(Exception):
	"""入会費の支払いを記録・取り消しできない（#349）

	レスポンスの detail には、code と response_detail（固定文言）を使う。
	"""

	MESSAGES = {
		"already_recorded": "支払いはすでに記録されています",
		"not_recorded": "支払いの記録がありません",
		"not_recorder": "記録を取り消せるのは、その支払いを記録した管理者だけです",
		"already_joined": "本入会が済んでいるため、記録を取り消せません",
	}

	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		return self.MESSAGES[self.code]


class PersonMergeError(Exception):
	"""アカウントを変えた人の統合ができない（#429）

	レスポンスの detail には、code と response_detail（固定文言）を使う。
	"""

	MESSAGES = {
		"same_account": "前のアカウントと今のアカウントに、同じものが指定されています",
		"old_not_found": "前のアカウントに、引き継ぐ記録がありません",
		"old_in_server": "前のアカウントが、まだサーバーにいます",
		"new_not_in_server": "今のアカウントが、サーバーにいません",
		"sub_account": "サブアカウントは統合できません",
		"already_merged": "この 2 つのアカウントは、すでに統合されています",
		"new_is_former": "今のアカウントは、ほかの人の前のアカウントです",
		"both_have_profile": "両方のアカウントに、学生情報が登録されています",
		"membership_conflict": "片方が会員、もう片方が OB/OG です",
		"sub_account_limit": "サブアカウントの数が上限を超えます",
		"role_not_configured": "引き継ぐ会員種別のロールが設定されていません",
		"survey_overlap": "両方のアカウントで、同じ年度のアンケートに答えています",
		"year_end_overlap": "両方のアカウントに、同じ年度の進級・卒業の回答があります",
		"plan_changed": "確認した後に、統合する内容が変わりました",
	}

	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		return self.MESSAGES[self.code]


class YearEndError(Exception):
	"""進級・卒業の確認で、操作や回答を受け付けられない（#353）

	レスポンスの detail には、code と response_detail（固定文言）を使う。
	"""

	MESSAGES = {
		"not_in_season": "確認を始められるのは 2 月と 3 月だけです",
		"invalid_closing_date": "締め切りは、今日から 4 月 30 日までの日付にしてください",
		"already_started": "この年度の確認は、すでに始まっています",
		"discord_not_configured": "Discord への投稿に必要な設定が足りません",
		"not_started": "この年度の確認は、まだ始まっていません",
		"already_posting": "Discord に投稿しています。しばらく待ってから、もう一度お試しください",
		"closed": "回答の受付は終了しています",
		"not_target": "回答の対象ではありません",
		"not_member": "届け出を出せるのは会員だけです",
		"still_open": "締め切りの前は反映できません",
		"plan_changed": "確認した後に、反映する内容が変わりました",
		"obog_role_not_configured": "OB/OG のロールが設定されていないため、反映できません",
	}

	def __init__(self, code: str) -> None:
		self.code = code
		super().__init__(self.response_detail)

	@property
	def response_detail(self) -> str:
		return self.MESSAGES[self.code]
