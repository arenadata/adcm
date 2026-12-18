import type React from 'react';
import ConfigurationHeader from '@commonComponents/configuration/ConfigurationHeader/ConfigurationHeader';
import ConfigurationLayout from '@commonComponents/configuration/ConfigurationLayout/ConfigurationLayout';
import ConfigurationFormContextProvider from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContextProvider';
import ConfigurationSubHeader from '@commonComponents/configuration/ConfigurationSubHeader/ConfigurationSubHeader';
import ConfigurationMain from '@commonComponents/configuration/ConfigurationMain/ConfigurationMain';
import { canSaveConfiguration } from '@commonComponents/configuration/canSaveConfiguration';
import { useSettingsConfigurationsCompare } from './useSettingsConfigurationsCompare';
import { useSettingsConfiguration } from './useSettingsConfiguration';
import s from './SettingsConfiguration.module.scss';
import ConfigurationMinimap from '@commonComponents/configuration/ConfigurationMinimap/ConfigurationMinimap';

const SettingsConfiguration: React.FC = () => {
  const {
    configVersions,
    selectedConfigId,
    setSelectedConfigId,
    draftConfiguration,
    selectedConfiguration,
    onSave,
    onReset,
    setDraftConfiguration,
    isConfigurationLoading,
  } = useSettingsConfiguration();

  const compareOptions = useSettingsConfigurationsCompare();

  return (
    <div className={s.settingsConfiguration}>
      <ConfigurationLayout
        versions={
          <ConfigurationHeader
            configVersions={configVersions}
            selectedConfigId={selectedConfigId}
            setSelectedConfigId={setSelectedConfigId}
            draftConfiguration={draftConfiguration}
            compareOptions={compareOptions}
          />
        }
      >
        <ConfigurationFormContextProvider>
          <ConfigurationSubHeader
            onSave={onSave}
            onRevert={onReset}
            isViewDraft={selectedConfigId === 0}
            canSave={canSaveConfiguration(selectedConfigId, configVersions)}
          />
          <ConfigurationMinimap>
            <ConfigurationMain
              isLoading={isConfigurationLoading}
              configuration={selectedConfiguration}
              onChangeConfiguration={setDraftConfiguration}
            />
          </ConfigurationMinimap>
        </ConfigurationFormContextProvider>
      </ConfigurationLayout>
    </div>
  );
};

export default SettingsConfiguration;
