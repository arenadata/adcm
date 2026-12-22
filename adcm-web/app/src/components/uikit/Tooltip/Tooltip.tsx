import React, { useState } from 'react';
import type { OffsetOptions } from '@floating-ui/react';
import {
  autoUpdate,
  flip,
  offset,
  shift,
  useDismiss,
  useFloating,
  useFocus,
  useHover,
  useClick,
  useInteractions,
  useRole,
  FloatingPortal,
} from '@floating-ui/react';
import type { Placement } from '@floating-ui/dom';
import { useForwardRef } from '@hooks';
import type { ChildWithRef } from '@uikit/types/element.types';
import cn from 'classnames';
import s from './Tooltip.module.scss';
import { textToDataTestValue } from '@utils/dataTestUtils';
import { getElementRef } from '@utils/reactUtils';

export interface TooltipProps {
  label: React.ReactNode;
  placement?: Placement;
  offset?: OffsetOptions;
  children: ChildWithRef;
  className?: string;
  closeDelay?: number;
  dataTest?: string;
}

const Tooltip: React.FC<TooltipProps> = ({
  children,
  label,
  className,
  placement = 'top' as Placement,
  offset: offsetValue = 10,
  closeDelay = 0,
  dataTest,
}) => {
  const [isOpen, setIsOpen] = useState(false);

  const { refs, floatingStyles, context } = useFloating({
    open: isOpen,
    onOpenChange: setIsOpen,
    placement,
    // Make sure the tooltip stays on the screen
    whileElementsMounted: autoUpdate,
    middleware: [
      offset(offsetValue),
      flip({
        fallbackAxisSideDirection: 'start',
      }),
      shift({ padding: 8 }),
    ],
  });

  const hover = useHover(context, {
    move: false,
    delay: {
      open: 0,
      close: closeDelay,
    },
  });
  const click = useClick(context);
  const focus = useFocus(context);
  const dismiss = useDismiss(context);
  // Role props for screen readers
  const role = useRole(context, { role: 'tooltip' });

  const { getReferenceProps, getFloatingProps } = useInteractions([hover, focus, click, dismiss, role]);

  const ref = useForwardRef(refs.setReference, getElementRef(children));

  const targetElement = React.Children.only(children);

  const dataTestValue = dataTest
    ? dataTest
    : (typeof label === 'string' && textToDataTestValue(label)) || 'tooltip-container';

  return (
    <>
      {React.cloneElement(targetElement, getReferenceProps({ ...children.props, ref }))}
      <FloatingPortal>
        {isOpen && (
          <div
            ref={refs.setFloating}
            className={cn(s.tooltip, className)}
            style={floatingStyles}
            {...getFloatingProps()}
            data-test={dataTestValue}
          >
            {label}
          </div>
        )}
      </FloatingPortal>
    </>
  );
};
export default Tooltip;
