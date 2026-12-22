import type { RefObject } from 'react';
import { useEffect } from 'react';
import { autoUpdate } from '@floating-ui/react';
import { useMainLayoutMainContentRef } from '@hooks/useMainLayoutMainContentRef';

const wrapperPadding = 24;
// wrapper padding + the biggest bottom margin of the pages (30px)
const spaceBelow = 54;

export const useConfigurationLayoutHeight = (layoutRef: RefObject<HTMLElement | null>) => {
  const { wrapperRef } = useMainLayoutMainContentRef();

  useEffect(() => {
    const layout = layoutRef.current;
    const wrapper = wrapperRef.current;
    if (!layout || !wrapper) return;

    const updateHeight = () => {
      const top = layout.getBoundingClientRect().top - wrapper.getBoundingClientRect().top;
      const minHeight = wrapper.clientHeight - spaceBelow - (top + wrapper.scrollTop);
      const maxHeight = wrapper.clientHeight - spaceBelow - Math.max(top, wrapperPadding);

      layout.style.setProperty('--configuration-layout-min-height', `${Math.floor(minHeight)}px`);
      layout.style.setProperty('--configuration-versions-max-height', `${Math.floor(maxHeight)}px`);
    };

    // layoutShift misses some moves of the layout, elementResize causes "ResizeObserver loop" errors
    return autoUpdate(layout, wrapper, updateHeight, {
      animationFrame: true,
      layoutShift: false,
      elementResize: false,
    });
  }, [layoutRef, wrapperRef]);
};
