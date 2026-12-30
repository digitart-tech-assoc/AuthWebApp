// 役割: 入会費の清算と、清算後の一覧の読み込み直しの順序

import type { PaymentResult } from "@/actions/members";

type SettlePaymentSteps = {
  /** 清算を登録する。失敗は `ok: false` か例外で返る */
  register: () => Promise<PaymentResult>;
  /** 清算の結果が決まったときに 1 回だけ呼ぶ。一覧の読み込み直しは待たない */
  onSettled: (result: PaymentResult) => void;
  /** 一覧を読み込み直す。失敗したときの表示は呼び出される側で行う */
  reload: () => Promise<void>;
};

/** 清算を登録し、成功したときと、ほかの管理者が先に記録していたときだけ一覧を読み込み直す */
export async function settlePayment({ register, onSettled, reload }: SettlePaymentSteps): Promise<void> {
  let result: PaymentResult = { ok: false, code: null };
  try {
    result = await register();
  } catch {
    // 例外の内容は表示に使わないため、失敗としてだけ扱う
  }
  onSettled(result);
  if (result.ok || result.code === "already_recorded") await reload();
}
