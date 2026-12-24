#pragma once

#include <cuda_runtime.h>

namespace sssp::device {

/// §5.1 单次分配内的设备视图。图的三个连续区间按 §5.0 排列。
struct Frontier {
    double* distance;       ///< d
    int* offsets;           ///< G 行偏移
    int* columns;           ///< G 列索引
    float* weights;         ///< G 边权（米）
    int* parent;            ///< parent
    int* current;           ///< F，松弛完成后复用作分块前缀
    int* next;              ///< nextF，压实前用作顶点锁
    int* neighbors;         ///< nbr
    unsigned char* mark;    ///< mark
    int vertices;           ///< |V|
    int active;             ///< |F|
};

/// 加载本轮内核，分离 CUDA 模块初始化与工作区分配。
cudaError_t prepare(int vertices, int active);

/// A1 在同一流按序发射松弛与压实内核，current 末槽接收有效项数，返回发射状态。
cudaError_t launch(Frontier view);

}  // namespace sssp::device
