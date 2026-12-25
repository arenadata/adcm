import type React from 'react';
import { useMemo, useRef, useState } from 'react';
import cn from 'classnames';
import CommonSelectField from '@uikit/Select/CommonSelect/CommonSelectField/CommonSelectField';
import Popover from '@uikit/Popover/Popover';
import PopoverPanelDefault from '@uikit/Popover/PopoverPanelDefault/PopoverPanelDefault';
import type { AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { renderConfigContent } from './ConfigurationCompareDialog.helpers';
import { COMPARE_CONFIG_PLACEHOLDER, COMPARE_DRAFT_LABEL } from './ConfigurationCompareDialog.constants';
import {
  buildCompareCandidatesTree,
  findConfigInCandidates,
  getCompareSelectionLabel,
} from './compareCandidatesTree.utils';
import ConfigurationCompareTreeNodes from './ConfigurationCompareTreeNodes';
import s from './ConfigurationCompareTreeSelect.module.scss';

type ConfigurationCompareTreeSelectProps = {
  candidates: AdcmConfigCompareCandidate[];
  value: AdcmConfigCompareSelection | null;
  onChange: (value: AdcmConfigCompareSelection) => void;
  draftCandidateId?: number | null;
  placeholder?: string;
};

const ConfigurationCompareTreeSelect: React.FC<ConfigurationCompareTreeSelectProps> = ({
  candidates,
  value,
  onChange,
  draftCandidateId = null,
  placeholder = COMPARE_CONFIG_PLACEHOLDER,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const containerRef = useRef<HTMLDivElement>(null);

  const tree = useMemo(
    () =>
      buildCompareCandidatesTree(candidates, {
        includeDraft: draftCandidateId != null,
        draftCandidateId: draftCandidateId ?? undefined,
      }),
    [candidates, draftCandidateId],
  );

  const selectedLabel = useMemo(() => getCompareSelectionLabel(candidates, value), [candidates, value]);

  const selectedContent = useMemo(() => {
    if (!value) return null;
    if (value.configId === 0) return COMPARE_DRAFT_LABEL;

    const found = findConfigInCandidates(candidates, value.configId, value.candidateId);
    if (!found) return null;

    return renderConfigContent(found.config.id, [found.config]);
  }, [value, candidates]);

  const handleToggle = (key: string) => {
    setExpanded((prev) => ({ ...prev, [key]: !(prev[key] ?? true) }));
  };

  const handleSelect = (selection: AdcmConfigCompareSelection) => {
    onChange(selection);
    setIsOpen(false);
  };

  return (
    <div className={s.configurationCompareTreeSelect} ref={containerRef}>
      <CommonSelectField
        onClick={() => setIsOpen((prev) => !prev)}
        isOpen={isOpen}
        value={selectedLabel}
        placeholder={placeholder}
        customValueRender={selectedContent}
      />
      <Popover isOpen={isOpen} onOpenChange={setIsOpen} triggerRef={containerRef} dependencyWidth="min-parent">
        <PopoverPanelDefault data-test="compare-config-tree-popover">
          <div className={cn(s.configurationCompareTreeSelect__panel, 'scroll')}>
            <ConfigurationCompareTreeNodes
              nodes={tree.children ?? []}
              selected={value}
              expanded={expanded}
              onToggle={handleToggle}
              onSelect={handleSelect}
            />
          </div>
        </PopoverPanelDefault>
      </Popover>
    </div>
  );
};

export default ConfigurationCompareTreeSelect;
