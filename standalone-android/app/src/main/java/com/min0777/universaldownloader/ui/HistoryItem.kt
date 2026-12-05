// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader.ui

data class HistoryItem(
    val url: String,
    val title: String,
    val size: String,
    val time: Long,
    val path: String = ""
)
