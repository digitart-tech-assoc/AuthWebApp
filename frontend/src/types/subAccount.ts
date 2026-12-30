/** 本アカウントに紐づくサブアカウント。名前とアイコンは、取得できなければ null */
export interface SubAccount {
  discord_id: string;
  registered_at: string | null;
  username: string | null;
  display_name: string | null;
  avatar: string | null;
}

export interface SubAccountList {
  sub_accounts: SubAccount[];
  limit: number;
  /** 招待の対象になる種別か（member か OB/OG で、サブアカウントではない） */
  eligible: boolean;
  /** 今、招待を発行できるか（上限に達していないか） */
  can_invite: boolean;
}

export interface SubAccountInvite {
  token: string;
  expires_at: string;
}

export interface SubAccountInvitePreview {
  issuer: { username: string | null; display_name: string | null };
  expires_at: string;
  /** ログイン中のアカウントが、この招待で登録済みか */
  registered: boolean;
}

export interface SubAccountRegistration {
  registered: true;
  /** サーバーに参加しているか。確認できなければ null */
  in_server: boolean | null;
  roles_synced: boolean;
  discord_invite_url: string | null;
}
