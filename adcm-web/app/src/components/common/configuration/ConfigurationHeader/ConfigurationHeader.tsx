import type React from 'react';
import { useMemo, useState } from 'react';
import ConfigurationVersions from '../ConfigurationVersions/ConfigurationVersions';
import type {
  AdcmCompareCandidateObject,
  AdcmConfigCompareCandidate,
  AdcmConfigCompareSelection,
  AdcmConfigShortView,
  AdcmConfiguration,
} from '@models/adcm';
import type { SelectVersionAction } from '../ConfigVersionPanel/ConfigVersionPanel.types';
import { ConfigVersionAction } from '../ConfigVersionPanel/ConfigVersionPanel.types';
import type { ConfigurationsCompareOptions } from '../ConfigurationCompareDialog/ConfigurationCompareDialog';
import ConfigurationCompareDialog from '../ConfigurationCompareDialog/ConfigurationCompareDialog';

interface ConfigurationHeaderProps {
  configVersions: AdcmConfigShortView[];
  selectedConfigId: AdcmConfigShortView['id'] | null;
  setSelectedConfigId: (id: AdcmConfigShortView['id'] | null) => void;
  draftConfiguration: AdcmConfiguration | null;
  compareOptions: ConfigurationsCompareOptions;
}

const FALLBACK_CANDIDATE_ID = 0;

const buildCurrentCandidate = (
  currentObjectPath: AdcmCompareCandidateObject[] | undefined,
  currentCandidateId: number,
  configVersions: AdcmConfigShortView[],
): AdcmConfigCompareCandidate => ({
  objects: currentObjectPath?.length
    ? currentObjectPath
    : [{ id: currentCandidateId, type: 'cluster', name: 'Current' }],
  configs: configVersions,
});

const ConfigurationHeader: React.FC<ConfigurationHeaderProps> = ({
  draftConfiguration,
  configVersions,
  selectedConfigId,
  compareOptions,
  ...props
}) => {
  const [comparedSelection, setComparedSelection] = useState<AdcmConfigCompareSelection | null>(null);

  const currentCandidateId = compareOptions.currentCandidateId ?? FALLBACK_CANDIDATE_ID;

  const compareCandidates = useMemo<AdcmConfigCompareCandidate[]>(() => {
    const currentCandidate = buildCurrentCandidate(
      compareOptions.currentObjectPath,
      compareOptions.currentCandidateId ?? FALLBACK_CANDIDATE_ID,
      configVersions,
    );
    const currentLeafId = currentCandidate.objects.at(-1)?.id;

    if (compareOptions.compareCandidates === undefined) {
      return [currentCandidate];
    }

    return compareOptions.compareCandidates.map((candidate) =>
      candidate.objects.at(-1)?.id === currentLeafId
        ? { ...candidate, objects: currentCandidate.objects, configs: configVersions }
        : candidate,
    );
  }, [
    compareOptions.compareCandidates,
    compareOptions.currentObjectPath,
    compareOptions.currentCandidateId,
    configVersions,
  ]);

  const dialogCompareOptions = useMemo(
    () => ({
      ...compareOptions,
      compareCandidates,
      currentCandidateId,
    }),
    [compareOptions, compareCandidates],
  );

  const onSelectAction = ({ action, configId }: SelectVersionAction) => {
    if (action === ConfigVersionAction.Compare && configId !== null) {
      setComparedSelection({ configId, candidateId: currentCandidateId });
    }
  };

  const leftSelection = useMemo<AdcmConfigCompareSelection | null>(() => {
    if (comparedSelection === null || selectedConfigId === null) return null;
    return { configId: selectedConfigId, candidateId: comparedSelection.candidateId };
  }, [comparedSelection, selectedConfigId]);

  const isCompareAvailable = compareOptions.isCompareAvailable ?? false;

  return (
    <>
      <ConfigurationCompareDialog
        leftSelection={leftSelection}
        rightSelection={comparedSelection}
        draftConfiguration={draftConfiguration}
        compareOptions={dialogCompareOptions}
        onClose={() => setComparedSelection(null)}
      />
      <ConfigurationVersions
        configVersions={configVersions}
        selectedConfigId={selectedConfigId}
        isShowDraft={draftConfiguration !== null}
        onSelectAction={onSelectAction}
        isCompareAvailable={isCompareAvailable}
        {...props}
      />
    </>
  );
};
export default ConfigurationHeader;
