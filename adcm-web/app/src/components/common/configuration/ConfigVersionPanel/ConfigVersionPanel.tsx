import type React from 'react';
import { useRef } from 'react';
import cn from 'classnames';
import ConfigVersionCell from './ConfigVersionCell/ConfigVersionCell';
import s from './ConfigVersionPanel.module.scss';
import type { ConfigVersion, SelectVersionAction } from './ConfigVersionPanel.types';
import { useStore } from '@hooks';

interface ConfigVersionPanelProps {
  configsVersions: ConfigVersion[];
  onSelectConfigVersion: (configId: ConfigVersion['id']) => void;
  onSelectAction: (props: SelectVersionAction) => void;
  selectedConfigId: ConfigVersion['id'];
  isShowDraft?: boolean;
  draftDescription?: string;
  onChangeDraftDescription?: (desc: string) => void;
  isCompareAvailable?: boolean;
}

const getDraftVersionConfig = (draftDescription: string, username: string): ConfigVersion => ({
  id: 0,
  creationTime: '',
  description: draftDescription,
  isCurrent: false,
  createdBy: username,
});

const ConfigVersionPanel: React.FC<ConfigVersionPanelProps> = ({
  configsVersions,
  onSelectConfigVersion,
  onSelectAction,
  selectedConfigId,
  isShowDraft = false,
  draftDescription = '',
  isCompareAvailable = true,
}) => {
  const panelRef = useRef<HTMLDivElement>(null);
  const username = useStore((state) => state.auth.username);
  const isConfigurationUpdated = useStore((state) => state.adcm.entityConfiguration.isConfigurationUpdated);

  return (
    <div ref={panelRef} className={cn(s.configVersionPanel, 'scroll')} data-test="configuration-version-container">
      <div className={s.configVersionPanel__content} data-test="configuration-version-content">
        {isShowDraft && (
          <ConfigVersionCell
            configVersion={getDraftVersionConfig(draftDescription, username)}
            onSelectConfigVersion={onSelectConfigVersion}
            onSelectAction={onSelectAction}
            isSelected={selectedConfigId === 0}
            isConfigurationUpdated={false}
            scrollContainerRef={panelRef}
            isCompareAvailable={isCompareAvailable}
          />
        )}
        {configsVersions.map((config) => (
          <ConfigVersionCell
            key={config.id}
            configVersion={config}
            onSelectConfigVersion={onSelectConfigVersion}
            onSelectAction={onSelectAction}
            isSelected={selectedConfigId === config.id}
            isConfigurationUpdated={isConfigurationUpdated && config.isCurrent}
            scrollContainerRef={panelRef}
            isCompareAvailable={isCompareAvailable}
          />
        ))}
      </div>
    </div>
  );
};

export default ConfigVersionPanel;
