"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { Icon } from "@/components/icons";
import { ApiError, explainProblem } from "@/lib/api";
import { chooseModel, loadModels, useChosenModel, useKeys, useModelLists, type ChosenModel } from "@/lib/keys";
import { PROVIDERS } from "@/lib/providers";

type ModelPickerProps = {
  /** True if the question has photos. Then the list says which models can't see them. */
  hasPhoto: boolean;
  onAddKey: () => void;
  /** Called however the dialog is closed. */
  onClose: () => void;
};

const optionId = ({ provider, id }: ChosenModel) => `model-${provider}-${id}`;

/** Lists every model that the saved keys unlock, with a search box on top. */
export function ModelPicker({ hasPhoto, onAddKey, onClose }: ModelPickerProps) {
  const keys = useKeys();
  const lists = useModelLists();
  const chosen = useChosenModel();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [search, setSearch] = useState("");
  /** The option that Enter chooses. The arrow keys move it. */
  const [activeId, setActiveId] = useState(chosen ? optionId(chosen) : "");

  useEffect(() => {
    dialogRef.current?.showModal();
    loadModels();
  }, []);

  useEffect(() => {
    document.getElementById(activeId)?.scrollIntoView({ block: "nearest" });
  }, [activeId, lists]);

  const words = search.toLowerCase().split(/\s+/);
  const groups = PROVIDERS.filter(({ id }) => keys?.[id]).map((provider) => {
    const list = lists?.[provider.id];
    const models: ChosenModel[] = (Array.isArray(list) ? list : [])
      .filter(({ id, name }) => {
        const text = `${provider.name} ${name} ${id}`.toLowerCase();
        return words.every((word) => text.includes(word));
      })
      .map((model) => ({ ...model, provider: provider.id }));
    return { provider, models, isLoading: !list, problem: list instanceof ApiError ? list : undefined };
  });
  const options = groups.flatMap(({ models }) => models);
  const isLoading = groups.some((group) => group.isLoading);

  function choose(model: ChosenModel) {
    chooseModel(model);
    dialogRef.current?.close();
  }

  function handleSearch(text: string) {
    setSearch(text);
    setActiveId("");
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const index = options.findIndex((model) => optionId(model) === activeId);

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      // Up from the first option, or with none active, goes to the last one.
      const next = event.key === "ArrowDown" ? index + 1 : Math.max(index, 0) - 1;
      const model = options.at(next % options.length);
      if (model) setActiveId(optionId(model));
    } else if (event.key === "Enter" && !event.nativeEvent.isComposing) {
      event.preventDefault();
      // After a search, Enter takes the first result.
      const model = options[Math.max(index, 0)];
      if (model) choose(model);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      aria-label="Choose a model"
      className="dialog h-[min(38rem,calc(100dvh-2rem))] w-[min(34rem,calc(100%-2rem))] flex-col open:flex"
    >
      <div className="flex items-center gap-2 border-b border-hairline px-5 py-3">
        <Icon name="search" />
        <input
          type="text"
          role="combobox"
          aria-label="Search models"
          aria-expanded="true"
          aria-controls="model-list"
          aria-activedescendant={activeId || undefined}
          autoComplete="off"
          autoFocus
          placeholder="Search models"
          value={search}
          onChange={(event) => handleSearch(event.target.value)}
          onKeyDown={handleKeyDown}
          className="min-w-0 flex-1 bg-transparent pt-2.5 pb-1.5 outline-none placeholder:text-muted"
        />
        <button type="button" className="button-icon" aria-label="Close" onClick={() => dialogRef.current?.close()}>
          <Icon name="close" />
        </button>
      </div>

      <div id="model-list" role="listbox" aria-label="Models" className="flex-1 overflow-y-auto px-2 pb-2">
        {groups.map(({ provider, models, isLoading, problem }) => (
          <div key={provider.id} role="group" aria-labelledby={`models-${provider.id}`} hidden={!isLoading && !problem && models.length === 0}>
            <h3 id={`models-${provider.id}`} className="sticky top-0 z-10 bg-sheet px-3 pt-4 pb-1 text-muted">
              {provider.name}
            </h3>
            {isLoading && <p className="px-3 py-2">Loading models…</p>}
            {problem && <p className="px-3 py-2 text-danger">{explainProblem(problem.code, provider.name)}</p>}
            {models.map((model) => {
              const isChosen = chosen?.provider === model.provider && chosen.id === model.id;
              return (
                <div
                  key={model.id}
                  id={optionId(model)}
                  role="option"
                  aria-selected={isChosen}
                  data-active={optionId(model) === activeId || undefined}
                  className="option"
                  onClick={() => choose(model)}
                >
                  <span className="wrap-anywhere">{model.name}</span>
                  {hasPhoto && model.sees_photos === false && (
                    <span className="ml-auto shrink-0 text-sm text-muted">Can&apos;t see photos</span>
                  )}
                  {isChosen && <Icon name="check" />}
                </div>
              );
            })}
          </div>
        ))}
        {options.length === 0 && !isLoading && search && (
          <p className="px-3 py-6 text-muted">No model matches “{search}”.</p>
        )}
      </div>

      <div className="border-t border-hairline px-2 py-2">
        <button type="button" className="button-text" onClick={() => { dialogRef.current?.close(); onAddKey(); }}>
          <Icon name="plus" />
          Add a key for more models
        </button>
      </div>
    </dialog>
  );
}
