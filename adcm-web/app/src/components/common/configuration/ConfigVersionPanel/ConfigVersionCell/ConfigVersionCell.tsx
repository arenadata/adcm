import type React from 'react';
import { useEffect, useRef } from 'react';
import { Button, Icon, Tooltip } from '@uikit';
import s from './ConfigVersionCell.module.scss';
import ActionMenu from '@uikit/ActionMenu/ActionMenu';
import { dateToString } from '@utils/date/dateConvertUtils';
import cn from 'classnames';
import type { ConfigVersion, SelectVersionAction } from '../ConfigVersionPanel.types';
import { ConfigVersionAction } from '../ConfigVersionPanel.types';

interface ConfigVersionCellProps {
  configVersion: ConfigVersion;
  onSelectConfigVersion: (configId: ConfigVersion['id']) => void;
  onSelectAction: (props: SelectVersionAction) => void;
  isSelected: boolean;
  isConfigurationUpdated?: boolean;
  scrollContainerRef: React.RefObject<HTMLDivElement | null>;
  isCompareAvailable?: boolean;
}

const prepareDate = (value: string) => {
  return dateToString(new Date(value), { toUtc: true });
};

const ConfigVersionCell: React.FC<ConfigVersionCellProps> = ({
  configVersion,
  onSelectAction,
  onSelectConfigVersion,
  isSelected = false,
  isConfigurationUpdated = false,
  scrollContainerRef,
  isCompareAvailable = true,
}) => {
  const cellRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const cell = cellRef.current;
    const container = scrollContainerRef.current;
    if (!isSelected || !cell || !container) return;

    // scrollIntoView would scroll the whole page too
    const cellRect = cell.getBoundingClientRect();
    const containerRect = container.getBoundingClientRect();

    if (cellRect.top < containerRect.top) {
      container.scrollTop -= containerRect.top - cellRect.top;
    } else if (cellRect.bottom > containerRect.bottom) {
      container.scrollTop += cellRect.bottom - containerRect.bottom;
    }
  }, [isSelected, scrollContainerRef]);

  const actionsOptions = [
    {
      value: ConfigVersionAction.Compare,
      label: 'Compare',
      disabled: !isCompareAvailable,
    },
  ];

  const handleSelectAction = (action: ConfigVersionAction | null) => {
    action && onSelectAction({ action, configId: configVersion.id });
  };

  const handleSelectCell = () => {
    onSelectConfigVersion(configVersion.id);
  };

  return (
    <div
      ref={cellRef}
      className={cn(s.configVersionCell, {
        [s.configVersionCell_selected]: isSelected,
        [s.configVersionCell_updated]: isConfigurationUpdated,
      })}
      onClick={handleSelectCell}
    >
      <div className={s.configVersionCell__header}>
        <div className={s.configVersionCell__title}>
          {configVersion.isCurrent ? 'current' : ''}
          {configVersion.id === 0 ? 'Editing mode' : ''}
          {isConfigurationUpdated && (
            <Tooltip label="The configuration was updated due to parallel operations." placement="bottom">
              <Icon name="hint-mark" size={16} className={s.configVersionCell__warningIcon} />
            </Tooltip>
          )}
        </div>
        <div onClick={(event) => event.stopPropagation()}>
          <ActionMenu placement="bottom-end" value={null} options={actionsOptions} onChange={handleSelectAction}>
            <Button variant="tertiary" iconLeft="dots" disabled={!isCompareAvailable} />
          </ActionMenu>
        </div>
      </div>
      <div>{configVersion.creationTime ? prepareDate(configVersion.creationTime) : <>&nbsp;</>}</div>
      <div className={s.configVersionCell__createdBy}>{configVersion.createdBy}</div>
      <div className={s.configVersionCell__description}>{configVersion.description}</div>
    </div>
  );
};

export default ConfigVersionCell;
