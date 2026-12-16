"use client";

import { useState } from "react";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { btnPrimary, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles";
import SurveyQuestion from "./SurveyQuestion";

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

  const toggleMulti = (key: keyof SurveyAnswers, value: string) => {
    setAnswers((prev) => {
      const arr = (prev[key] as unknown as string[]) || [];
      const exists = arr.includes(value);
      const next = exists ? arr.filter((v) => v !== value) : [...arr, value];
      return { ...prev, [key]: next } as SurveyAnswers;
    });
  };

  const digitartOtherMissing = answers.digitart_channels.includes("その他") && answers.digitart_channels_other.trim() === "";
  const circleOtherMissing = answers.circle_search_channels.includes("その他") && answers.circle_search_other.trim() === "";
  const discordOtherMissing = answers.discord_invite_source === "その他" && answers.discord_invite_other.trim() === "";
  const fieldsOtherMissing = answers.interested_fields.includes("その他") && answers.interested_fields_other.trim() === "";
  const motivationsOtherMissing = answers.motivations.includes("その他") && answers.motivations_other.trim() === "";

  const hasOtherErrors = digitartOtherMissing || circleOtherMissing || discordOtherMissing || fieldsOtherMissing || motivationsOtherMissing;

  const handleNext = () => {
    if (hasOtherErrors) return;
    onComplete(answers);
  };

  return (
    <div className={`${panel} flex flex-col gap-7`}>
      <h2 className={panelTitle}>アンケート</h2>

      <SurveyQuestion
        type="checkbox"
        name="digitart_channels"
        title="1. Digitartの認知経路"
        description="Digitartをどのようにして知りましたか？(複数選択可)"
        options={OPTIONS_A}
        isSelected={(opt) => answers.digitart_channels.includes(opt)}
        onSelect={(opt) => toggleMulti("digitart_channels", opt)}
        other={answers.digitart_channels_other}
        onOtherChange={(value) => setAnswers({ ...answers, digitart_channels_other: value })}
        otherMissing={digitartOtherMissing}
      />
      <SurveyQuestion
        type="checkbox"
        name="circle_search_channels"
        title="2. サークルの認知経路"
        description="サークルを探す際になにを使いましたか？(複数選択可)"
        options={OPTIONS_A}
        isSelected={(opt) => answers.circle_search_channels.includes(opt)}
        onSelect={(opt) => toggleMulti("circle_search_channels", opt)}
        other={answers.circle_search_other}
        onOtherChange={(value) => setAnswers({ ...answers, circle_search_other: value })}
        otherMissing={circleOtherMissing}
      />
      <SurveyQuestion
        type="radio"
        name="discord_invite_source"
        title="3. Discordへの参加経路"
        description="Discordサーバーの招待はどこでもらいましたか？"
        options={OPTIONS_DISCORD}
        isSelected={(opt) => answers.discord_invite_source === opt}
        onSelect={(opt) => setAnswers({ ...answers, discord_invite_source: opt })}
        other={answers.discord_invite_other}
        onOtherChange={(value) => setAnswers({ ...answers, discord_invite_other: value })}
        otherMissing={discordOtherMissing}
      />
      <SurveyQuestion
        type="checkbox"
        name="interested_fields"
        title="4. 希望する活動分野"
        description="主に興味のある活動分野はなんですか？(複数選択可)"
        options={OPTIONS_FIELDS}
        isSelected={(opt) => answers.interested_fields.includes(opt)}
        onSelect={(opt) => toggleMulti("interested_fields", opt)}
        other={answers.interested_fields_other}
        onOtherChange={(value) => setAnswers({ ...answers, interested_fields_other: value })}
        otherMissing={fieldsOtherMissing}
      />
      <SurveyQuestion
        type="checkbox"
        name="motivations"
        title="5. 活動目的"
        description="当サークルに参加する主な目的は何ですか？(複数選択可)"
        options={OPTIONS_MOTIVATION}
        isSelected={(opt) => answers.motivations.includes(opt)}
        onSelect={(opt) => toggleMulti("motivations", opt)}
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
