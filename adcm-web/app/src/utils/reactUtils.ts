import React from 'react';
import type { ChildWithRef } from '@uikit/types/element.types';

const isRefProp = Number.parseInt(React.version, 10) >= 19;

// React 19 keeps ref in props, React 18 on the element
export const getElementRef = (element: ChildWithRef) => (isRefProp ? element.props.ref : element.ref);
