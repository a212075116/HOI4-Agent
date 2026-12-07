#pragma once
static inline bool TemplateGridHeaderValid(int width,int height,int capacity,int count) {
    return width>0 && width<=64 && height>0 && height<=64 && capacity>=0 && capacity<=4096 &&
           count>=0 && count<=capacity && count<=width*height;
}
