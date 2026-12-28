import type React from 'react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { DialogV2, LabeledField } from '@uikit';
import type {
  AdcmCompareCandidateObject,
  AdcmConfigCompareCandidate,
  AdcmConfigCompareSelection,
  AdcmConfiguration,
  AdcmFullConfigurationInfo,
} from '@models/adcm';
import CompareJson from '@uikit/CompareJson/CompareJson';
import cn from 'classnames';
import s from './ConfigurationCompareDialog.module.scss';
import type { JSONObject } from '@models/json';
import { getCompareView } from './CompareConfiguration.utils';
import { findConfigInCandidates } from './compareCandidatesTree.utils';
import ConfigurationCompareTreeSelect from './ConfigurationCompareTreeSelect';
import { useStore } from '@hooks';

export type ConfigurationsCompareOptions = {
  leftConfiguration: AdcmFullConfigurationInfo | null;
  rightConfiguration: AdcmFullConfigurationInfo | null;
  getLeftConfig: (selection: AdcmConfigCompareSelection, candidate?: AdcmConfigCompareCandidate) => void;
  getRightConfig: (selection: AdcmConfigCompareSelection, candidate?: AdcmConfigCompareCandidate) => void;
  compareCandidates?: AdcmConfigCompareCandidate[];
  currentCandidateId?: number | null;
  currentObjectPath?: AdcmCompareCandidateObject[];
  isCompareAvailable?: boolean;
};

interface ConfigurationCompareDialogProps {
  leftSelection: AdcmConfigCompareSelection | null;
  rightSelection: AdcmConfigCompareSelection | null;
  compareOptions: ConfigurationsCompareOptions;
  draftConfiguration: AdcmConfiguration | null;
  onClose: () => void;
}

const noDialogControl = <></>;

const resolveConfigurationForSelection = (
  selection: AdcmConfigCompareSelection | null,
  storeConfiguration: AdcmFullConfigurationInfo | null,
  draftConfiguration: AdcmFullConfigurationInfo | null,
): AdcmFullConfigurationInfo | null => {
  if (!selection) return null;
  if (selection.configId === 0) return draftConfiguration;
  if (storeConfiguration?.id === selection.configId) return storeConfiguration;
  return null;
};

const toCompareView = (configuration: AdcmFullConfigurationInfo | null): JSONObject | null => {
  if (!configuration?.configuration) return null;
  const { schema, configurationData, attributes } = configuration.configuration;
  return getCompareView(schema, configurationData, attributes);
};

const ConfigurationCompareDialog: React.FC<ConfigurationCompareDialogProps> = ({
  onClose,
  leftSelection,
  rightSelection,
  draftConfiguration,
  compareOptions: {
    leftConfiguration,
    rightConfiguration,
    getLeftConfig,
    getRightConfig,
    compareCandidates = [],
    currentCandidateId = null,
  },
}) => {
  const [localLeftSelection, setLocalLeftSelection] = useState<AdcmConfigCompareSelection | null>(null);
  const [localRightSelection, setLocalRightSelection] = useState<AdcmConfigCompareSelection | null>(null);
  const isOpen = localLeftSelection !== null && localRightSelection !== null;

  const username = useStore((state) => state.auth.username);

  const draftFullConfigurationInfo = useMemo<AdcmFullConfigurationInfo | null>(() => {
    if (draftConfiguration === null) return null;

    return {
      id: 0,
      creationTime: '',
      description: '',
      createdBy: username,
      isCurrent: false,
      configuration: draftConfiguration,
    };
  }, [draftConfiguration, username]);

  const localLeftConfiguration = resolveConfigurationForSelection(
    localLeftSelection,
    leftConfiguration,
    draftFullConfigurationInfo,
  );
  const localRightConfiguration = resolveConfigurationForSelection(
    localRightSelection,
    rightConfiguration,
    draftFullConfigurationInfo,
  );

  const leftViewData = useMemo(() => toCompareView(localLeftConfiguration), [localLeftConfiguration]);
  const rightViewData = useMemo(() => toCompareView(localRightConfiguration), [localRightConfiguration]);

  useEffect(() => {
    setLocalLeftSelection((prev) => {
      if (leftSelection == null) return null;
      if (prev?.configId === leftSelection.configId && prev?.candidateId === leftSelection.candidateId) {
        return prev;
      }
      return leftSelection;
    });
    setLocalRightSelection((prev) => {
      if (rightSelection == null) return null;
      if (prev?.configId === rightSelection.configId && prev?.candidateId === rightSelection.candidateId) {
        return prev;
      }
      return rightSelection;
    });
  }, [leftSelection, rightSelection]);

  const compareCandidatesRef = useRef(compareCandidates);
  compareCandidatesRef.current = compareCandidates;

  const leftConfigId = localLeftSelection?.configId;
  const leftCandidateId = localLeftSelection?.candidateId;
  const rightConfigId = localRightSelection?.configId;
  const rightCandidateId = localRightSelection?.candidateId;

  useEffect(() => {
    if (leftConfigId == null || leftCandidateId == null || leftConfigId === 0) return;

    const selection = { configId: leftConfigId, candidateId: leftCandidateId };
    const found = findConfigInCandidates(compareCandidatesRef.current, leftConfigId, leftCandidateId);
    getLeftConfig(selection, found?.candidate);
  }, [leftConfigId, leftCandidateId, getLeftConfig]);

  useEffect(() => {
    if (rightConfigId == null || rightCandidateId == null || rightConfigId === 0) return;

    const selection = { configId: rightConfigId, candidateId: rightCandidateId };
    const found = findConfigInCandidates(compareCandidatesRef.current, rightConfigId, rightCandidateId);
    getRightConfig(selection, found?.candidate);
  }, [rightConfigId, rightCandidateId, getRightConfig]);

  const draftIdForTree = draftFullConfigurationInfo !== null ? currentCandidateId : null;

  if (!isOpen) return null;

  return (
    <DialogV2
      onCancel={onClose}
      dialogControls={noDialogControl}
      width="100%"
      height="100%"
      title="Compare configurations"
    >
      <div>
        <div className={s.configurationCompareDialog__toolbar}>
          <LabeledField label="Left Configuration">
            <ConfigurationCompareTreeSelect
              candidates={compareCandidates}
              value={localLeftSelection}
              onChange={setLocalLeftSelection}
              draftCandidateId={draftIdForTree}
            />
          </LabeledField>
          <LabeledField label="Right Configuration">
            <ConfigurationCompareTreeSelect
              candidates={compareCandidates}
              value={localRightSelection}
              onChange={setLocalRightSelection}
              draftCandidateId={draftIdForTree}
            />
          </LabeledField>
        </div>
        <div className={cn(s.configurationCompareDialog__body, 'scroll')}>
          {leftViewData && rightViewData && <CompareJson oldData={leftViewData} newData={rightViewData} />}
        </div>
      </div>
    </DialogV2>
  );
};

export default ConfigurationCompareDialog;
