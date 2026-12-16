// 役割: 文字を入力して候補を絞り込み、学部学科を選ぶ入力欄（学生番号から絞り込めないフォームで使う）

"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { ALL_DEPARTMENTS, filterDepartments } from "@/lib/validation";
import FormField, { describedBy, inputClass } from "./FormField";

interface DepartmentComboboxProps {
  id: string;
  /** 確定した学部学科。候補を選ぶまでは空文字 */
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  error?: string;
}

export default function DepartmentCombobox({ id, value, onChange, onBlur, error }: DepartmentComboboxProps) {
  const [text, setText] = useState(value);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const custom = text.trim();
  // 確定後に開き直したときは、選び直せるようにすべての候補を出す
  const matches = filterDepartments(value === "" ? text : "");
  const options = matches.map((department) => ({ value: department, label: department }));
  if (value === "" && custom !== "") {
    options.push({ value: custom, label: `「${custom}」をそのまま入力する` });
  }

  const listId = `${id}-list`;
  const optionId = (index: number) => `${id}-option-${index}`;

  function close() {
    setOpen(false);
    setActiveIndex(-1);
  }

  function select(next: string) {
    setText(next);
    onChange(next);
    close();
  }

  function moveTo(index: number) {
    setActiveIndex(index);
    document.getElementById(optionId(index))?.scrollIntoView({ block: "nearest" });
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    // 日本語の変換中のキー操作は、候補の操作として扱わない
    if (e.nativeEvent.isComposing) return;

    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (options.length === 0) return;
      if (!open) {
        setOpen(true);
        setActiveIndex(0);
      } else if (e.key === "ArrowDown") {
        moveTo((activeIndex + 1) % options.length);
      } else {
        moveTo(activeIndex <= 0 ? options.length - 1 : activeIndex - 1);
      }
    } else if (e.key === "Enter" && open) {
      e.preventDefault();
      if (activeIndex >= 0) select(options[activeIndex].value);
      else if (custom !== "" && matches.length === 1) select(matches[0]);
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      close();
    }
  }

  function handleBlur() {
    // 学生番号で絞り込むときと同じく、候補が 1 つに決まったら自動で選ぶ
    if (value === "" && custom !== "" && matches.length === 1) select(matches[0]);
    else close();
    onBlur?.();
  }

  return (
    <FormField
      id={id}
      label="学部学科"
      required
      hint="入力すると候補を絞り込めます（例：理工 情報、りこう）。候補にない場合は、そのまま入力できます。"
      error={error}
    >
      <div className="relative">
        <input
          id={id}
          role="combobox"
          className={`${inputClass} h-11 pr-10`}
          placeholder="学部名・学科名の一部を入力"
          autoComplete="off"
          maxLength={100}
          value={text}
          onChange={(e) => {
            const next = e.target.value;
            setText(next);
            onChange(ALL_DEPARTMENTS.includes(next) ? next : "");
            setOpen(true);
            setActiveIndex(-1);
          }}
          onClick={() => setOpen(true)}
          onKeyDown={handleKeyDown}
          onBlur={handleBlur}
          required
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={listId}
          aria-activedescendant={open && activeIndex >= 0 ? optionId(activeIndex) : undefined}
          aria-invalid={error !== undefined}
          aria-describedby={describedBy(id)}
        />
        <ChevronDown className="pointer-events-none absolute top-3.5 right-3 size-4 text-slate-600" aria-hidden="true" />
        <ul
          id={listId}
          role="listbox"
          aria-label="学部学科の候補"
          hidden={!open}
          className="absolute inset-x-0 top-full z-10 mt-2 max-h-72 overflow-y-auto rounded-md border border-slate-400 bg-white py-1"
        >
          {options.map((option, index) => (
            <li
              key={option.label}
              id={optionId(index)}
              role="option"
              aria-selected={option.value === value}
              className={`flex min-h-11 cursor-pointer items-center px-3 py-2 text-sm hover:bg-slate-100 aria-selected:font-semibold ${
                index === activeIndex ? "bg-slate-100" : ""
              }`}
              // 入力欄からフォーカスが外れて、選ぶ前に候補が閉じるのを防ぐ
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => select(option.value)}
            >
              {option.label}
            </li>
          ))}
        </ul>
        <span role="status" className="sr-only">
          {open && custom !== "" && value === "" ? `候補 ${matches.length} 件` : ""}
        </span>
      </div>
    </FormField>
  );
}
