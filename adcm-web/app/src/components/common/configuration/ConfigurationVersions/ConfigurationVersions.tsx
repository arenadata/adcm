import type React from 'react';
import ConfigVersionPanel from '../ConfigVersionPanel/ConfigVersionPanel';
import type { AdcmConfigShortView } from '@models/adcm';
import type { SelectVersionAction } from '../ConfigVersionPanel/ConfigVersionPanel.types';

interface ConfigurationVersionsProps {
  configVersions: AdcmConfigShortView[];
  selectedConfigId: AdcmConfigShortView['id'] | null;
  setSelectedConfigId: (id: AdcmConfigShortView['id'] | null) => void;
  isShowDraft?: boolean;
  onSelectAction: (props: SelectVersionAction) => void;
}

const ConfigurationVersions: React.FC<ConfigurationVersionsProps> = ({
  configVersions,
  selectedConfigId,
  setSelectedConfigId,
  isShowDraft,
  onSelectAction,
}) => {
  return (
    <ConfigVersionPanel
      configsVersions={configVersions}
      onSelectAction={onSelectAction}
      selectedConfigId={selectedConfigId}
      onSelectConfigVersion={setSelectedConfigId}
      isShowDraft={isShowDraft}
    />
  );
};
export default ConfigurationVersions;
