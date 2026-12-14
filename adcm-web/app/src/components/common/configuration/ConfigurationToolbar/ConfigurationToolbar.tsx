import type React from 'react';
import { useCallback, useRef } from 'react';
import Panel from '@uikit/Panel/Panel';
import SearchInput from '@uikit/SearchInput/SearchInput';
import { ButtonGroup, Switch } from '@uikit';
import { useResizeObserver } from '@hooks';
import Button from '@uikit/Button/Button';
import s from './ConfigurationToolbar.module.scss';
import { useConfigurationFormContext } from '@commonComponents/configuration/ConfigurationFormContext/ConfigurationFormContext.context';

interface ConfigurationToolbarProps {
  onSave: () => void;
  onRevert: () => void;
  isViewDraft: boolean;
  canSave: boolean;
}

const ConfigurationToolbar: React.FC<ConfigurationToolbarProps> = ({ onSave, onRevert, isViewDraft, canSave }) => {
  const { filter, onFilterChange, isValid, areExpandedAll, handleChangeExpandedAll, onChangeToolbarHeight } =
    useConfigurationFormContext();
  const toolbarRef = useRef<HTMLDivElement>(null);

  const handleResize = useCallback(() => {
    toolbarRef.current && onChangeToolbarHeight(toolbarRef.current.offsetHeight);
  }, [onChangeToolbarHeight]);

  useResizeObserver(toolbarRef, handleResize);

  const handleSearch = (e: React.ChangeEvent<HTMLInputElement>) => {
    onFilterChange({ title: e.target.value });
  };
  const handleShowAdvanced = (e: React.ChangeEvent<HTMLInputElement>) => {
    onFilterChange({ showAdvanced: e.target.checked });
  };

  return (
    <div ref={toolbarRef} className={s.configurationToolbarWrapper}>
      <Panel className={s.configurationToolbar} data-test="configuration-toolbar">
        <SearchInput
          placeholder="Search"
          value={filter.title}
          onChange={handleSearch}
          className={s.configurationToolbar__search}
        />

        <Switch
          isToggled={areExpandedAll}
          onChange={handleChangeExpandedAll}
          label="Expand content"
          className={s.configurationToolbar__switch}
        />
        <Switch
          isToggled={filter.showAdvanced}
          variant="blue"
          onChange={handleShowAdvanced}
          label="Advanced"
          className={s.configurationToolbar__switch}
        />

        <ButtonGroup className={s.configurationToolbar__buttons}>
          <Button variant="secondary" onClick={onRevert} disabled={!isViewDraft}>
            Discard changes
          </Button>
          <Button onClick={onSave} hasError={!isValid} disabled={!canSave || !isValid}>
            Save
          </Button>
        </ButtonGroup>
      </Panel>
    </div>
  );
};

export default ConfigurationToolbar;
