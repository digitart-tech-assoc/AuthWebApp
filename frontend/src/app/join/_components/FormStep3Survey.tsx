"use client";

import { useState } from "react";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { btnPrimary, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles";
import SurveyQuestion, { OTHER } from "./SurveyQuestion";
import type { SelectionRule } from "./surveySelection";

import type { SurveyAnswers } from "@/types/join";

interface Props {
  onBack: () => void;
  onComplete: (answers?: SurveyAnswers) => void;
}

const OPTIONS_A = [
  "新歓イベント(対面説明会)",
  "公式SNS(X/Instagram)",
  "公式ウェブサイト",
  "非公式SNS/ウェブサイト",
  "大学アプリ・掲示板",
  "先輩・友人からの紹介",
  "その他",
];

const OPTIONS_DISCORD = [
  "新歓イベント(QRコード)",
  "新歓イベント(SNSにDM)",
  "公式SNSでのDM",
  "仮入会フォーム(ウェブサイト)",
  "その他",
];

const OPTIONS_FIELDS = [
  "Web アプリ開発",
  "ゲーム開発",
  "AI/ML",
  "グラフィックス/3Dモデリング",
  "デザイン/イラスト",
  "サウンド",
  "特に決めていない",
  "その他",
];

const MULTIPLE: SelectionRule = { mode: "multiple" };
const SINGLE: SelectionRule = { mode: "single" };

const OPTIONS_MOTIVATION = [
  "スキルアップ・学習",
  "同じ興味を持つメンバーとの交流",
  "プロジェクト・作品制作",
  "将来のキャリアに活かしたい",
  "趣味として楽しみたい",
  "その他",
];

export default function FormStep3Survey({ onBack, onComplete }: Props) {
  const [answers, setAnswers] = useState<SurveyAnswers>({
    digitart_channels: [],
    digitart_channels_other: "",
    circle_search_channels: [],
    circle_search_other: "",
    discord_invite_other: "",
    discord_invite_source: null,
    interested_fields: [],
    interested_fields_other: "",
    motivations: [],
    motivations_other: "",
  });

  const discordInvite = answers.discord_invite_source ? [answers.discord_invite_source] : [];

  const otherMissing = (selected: readonly string[], other: string) => selected.includes(OTHER) && other.trim() === "";
  const digitartOtherMissing = otherMissing(answers.digitart_channels, answers.digitart_channels_other);
  const circleOtherMissing = otherMissing(answers.circle_search_channels, answers.circle_search_other);
  const discordOtherMissing = otherMissing(discordInvite, answers.discord_invite_other);
  const fieldsOtherMissing = otherMissing(answers.interested_fields, answers.interested_fields_other);
  const motivationsOtherMissing = otherMissing(answers.motivations, answers.motivations_other);

  const hasOtherErrors = digitartOtherMissing || circleOtherMissing || discordOtherMissing || fieldsOtherMissing || motivationsOtherMissing;

  const handleNext = () => {
    if (hasOtherErrors) return;
    // 「その他」の入力欄は選んだときだけ表示する。選択を外した後に残った記入は送らない
    const otherIfSelected = (selected: readonly string[], other: string) => (selected.includes(OTHER) ? other : "");
    onComplete({
      ...answers,
      digitart_channels_other: otherIfSelected(answers.digitart_channels, answers.digitart_channels_other),
      circle_search_other: otherIfSelected(answers.circle_search_channels, answers.circle_search_other),
      discord_invite_other: otherIfSelected(discordInvite, answers.discord_invite_other),
      interested_fields_other: otherIfSelected(answers.interested_fields, answers.interested_fields_other),
      motivations_other: otherIfSelected(answers.motivations, answers.motivations_other),
    });
  };

  return (
    <div className={`${panel} flex flex-col gap-7`}>
      <h2 className={panelTitle}>アンケート</h2>

      <SurveyQuestion
        name="digitart_channels"
        title="1. Digitartの認知経路"
        description="Digitartをどのようにして知りましたか？"
        options={OPTIONS_A}
        rule={MULTIPLE}
        value={answers.digitart_channels}
        onChange={(next) => setAnswers({ ...answers, digitart_channels: next })}
        other={answers.digitart_channels_other}
        onOtherChange={(value) => setAnswers({ ...answers, digitart_channels_other: value })}
        otherMissing={digitartOtherMissing}
      />
      <SurveyQuestion
        name="circle_search_channels"
        title="2. サークルの認知経路"
        description="サークルを探す際になにを使いましたか？"
        options={OPTIONS_A}
        rule={MULTIPLE}
        value={answers.circle_search_channels}
        onChange={(next) => setAnswers({ ...answers, circle_search_channels: next })}
        other={answers.circle_search_other}
        onOtherChange={(value) => setAnswers({ ...answers, circle_search_other: value })}
        otherMissing={circleOtherMissing}
      />
      <SurveyQuestion
        name="discord_invite_source"
        title="3. Discordへの参加経路"
        description="Discordサーバーの招待はどこでもらいましたか？"
        options={OPTIONS_DISCORD}
        rule={SINGLE}
        value={discordInvite}
        onChange={(next) => setAnswers({ ...answers, discord_invite_source: next[0] ?? null })}
        other={answers.discord_invite_other}
        onOtherChange={(value) => setAnswers({ ...answers, discord_invite_other: value })}
        otherMissing={discordOtherMissing}
      />
      <SurveyQuestion
        name="interested_fields"
        title="4. 希望する活動分野"
        description="主に興味のある活動分野はなんですか？"
        options={OPTIONS_FIELDS}
        rule={MULTIPLE}
        value={answers.interested_fields}
        onChange={(next) => setAnswers({ ...answers, interested_fields: next })}
        other={answers.interested_fields_other}
        onOtherChange={(value) => setAnswers({ ...answers, interested_fields_other: value })}
        otherMissing={fieldsOtherMissing}
      />
      <SurveyQuestion
        name="motivations"
        title="5. 活動目的"
        description="当サークルに参加する主な目的は何ですか？"
        options={OPTIONS_MOTIVATION}
        rule={MULTIPLE}
        value={answers.motivations}
        onChange={(next) => setAnswers({ ...answers, motivations: next })}
        other={answers.motivations_other}
        onOtherChange={(value) => setAnswers({ ...answers, motivations_other: value })}
        otherMissing={motivationsOtherMissing}
      />

      <PrivacyConsentNotice action="次へ進む" />

      <div className={formActions}>
        <button type="button" onClick={onBack} className={btnSecondary}>← 戻る</button>
        <button type="button" onClick={handleNext} className={btnPrimary} disabled={hasOtherErrors}>
          次へ
        </button>
      </div>
    </div>
  );
}
