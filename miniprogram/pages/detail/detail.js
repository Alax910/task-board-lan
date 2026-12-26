const api = require('../../utils/api');
const fmt = require('../../utils/format');

Page({
  data: {
    taskId: '',
    loading: true,
    task: null,
    user: null,
    canEdit: false,
    canDelete: false,
    canAnnotate: false,
    newChecklistText: '',
    statusOptions: [
      { key: 'todo', label: '未开始' },
      { key: 'doing', label: '推进中' },
      { key: 'blocked', label: '有卡点' },
      { key: 'done', label: '已完成' },
    ],
    updateStatus: 'doing',
    updateText: '',
    updateRemaining: '',
    pendingUploads: [],
    uploading: false,
    submittingUpdate: false,
    annTypes: [
      { key: 'guidance', label: '指导建议' },
      { key: 'risk', label: '风险提醒' },
      { key: 'revision', label: '整改要求' },
      { key: 'praise', label: '审阅认可' },
    ],
    annType: 'guidance',
    annText: '',
    commentText: '',
  },

  onLoad(options) {
    this.setData({ taskId: options.id || '' });
  },

  onShow() {
    const app = getApp();
    if (!app.globalData.token) {
      wx.reLaunch({ url: '/pages/login/login' });
      return;
    }
    this.loadDetail(false);
  },

  onPullDownRefresh() {
    this.loadDetail(true);
  },

  async loadDetail(fromPullDown = false) {
    this.setData({ loading: true });
    try {
      const [meRes, stateRes] = await Promise.all([api.getMe(), api.getState()]);
      const user = meRes.user;
      const usersMap = fmt.userMapByEmpNo(stateRes.users || []);
      const raw = (stateRes.tasks || []).find((t) => t.id === this.data.taskId);
      if (!raw) {
        this.setData({ task: null, loading: false });
        return;
      }

      const st = fmt.statusInfo(raw.status);
      const pr = fmt.priorityInfo(raw.priority);
      const cl = Array.isArray(raw.checklist) ? raw.checklist : [];
      const doneCnt = cl.filter((c) => c.done).length;

      const mapAtts = (atts) =>
        (atts || [])
          .filter(fmt.isImageAttachment)
          .map((a) => Object.assign({}, a, { fullUrl: api.resolveAssetUrl(a.url) }));

      const mapFiles = (atts) =>
        (atts || [])
          .filter((a) => !fmt.isImageAttachment(a))
          .map((a) => Object.assign({}, a, { fullUrl: api.resolveAssetUrl(a.url) }));

      const imageAttachments = mapAtts(raw.attachments);
      const fileAttachments = mapFiles(raw.attachments);
      const updates = (raw.updates || [])
        .slice()
        .reverse()
        .map((u) => {
          const ust = fmt.statusInfo(u.status);
          const imgs = mapAtts(u.attachments);
          const files = mapFiles(u.attachments);
          return Object.assign({}, u, {
            authorName: usersMap[u.empNo] ? usersMap[u.empNo].name : u.empNo,
            statusLabel: ust.label,
            statusCls: ust.cls,
            timeText: fmt.formatTime(u.time),
            imageAttachments: imgs,
            imageUrls: imgs.map((i) => i.fullUrl),
            fileAttachments: files,
          });
        });

      const annotations = (raw.annotations || []).map((a) =>
        Object.assign({}, a, {
          typeLabel: fmt.annotationLabel(a.type),
          authorName: usersMap[a.empNo] ? usersMap[a.empNo].name : a.empNo,
          timeText: fmt.formatTime(a.time),
        })
      );

      const comments = (raw.comments || []).map((c) =>
        Object.assign({}, c, {
          authorName: usersMap[c.empNo] ? usersMap[c.empNo].name : c.empNo,
          timeText: fmt.formatTime(c.time),
        })
      );

      const canEdit =
        fmt.hasPerm(user, 'edit_task') ||
        (fmt.hasPerm(user, 'edit_own_task') && raw.publisherId === user.empNo);
      const canDelete =
        fmt.hasPerm(user, 'delete_task') ||
        (fmt.hasPerm(user, 'delete_own_task') && raw.publisherId === user.empNo);

      this.setData({
        user,
        loading: false,
        canEdit,
        canDelete,
        canAnnotate: fmt.hasPerm(user, 'annotate'),
        updateStatus: raw.status || 'doing',
        task: {
          id: raw.id,
          title: raw.title,
          project: raw.project || '通用事项',
          content: raw.content || '',
          status: raw.status,
          statusLabel: st.label,
          statusCls: st.cls,
          priority: raw.priority || 'normal',
          priorityLabel: pr.label,
          priorityCls: pr.cls,
          publisherName: usersMap[raw.publisherId] ? usersMap[raw.publisherId].name : raw.publisherId,
          assigneeNames: (raw.assigneeIds || [])
            .map((id) => (usersMap[id] ? usersMap[id].name : id))
            .join('、'),
          deadlineText: fmt.formatDateShort(raw.deadlineAt),
          updatedText: fmt.formatTime(raw.updatedAt),
          checklist: cl,
          checklistDone: doneCnt,
          imageAttachments,
          imageUrls: imageAttachments.map((i) => i.fullUrl),
          fileAttachments,
          updates,
          annotations,
          comments,
        },
      });
    } catch (err) {
      this.setData({ loading: false });
      wx.showToast({ title: err.message || '加载失败', icon: 'none' });
    } finally {
      if (fromPullDown) wx.stopPullDownRefresh();
    }
  },

  onPreviewImage(e) {
    const { url, urls } = e.currentTarget.dataset;
    wx.previewImage({
      current: url,
      urls: urls && urls.length ? urls : [url],
    });
  },

  onOpenFile(e) {
    const { url, name } = e.currentTarget.dataset;
    if (!url) return;
    wx.showLoading({ title: '正在打开文件...' });
    wx.downloadFile({
      url,
      success: (res) => {
        wx.hideLoading();
        if (res.statusCode === 200) {
          wx.openDocument({
            filePath: res.tempFilePath,
            showMenu: true,
            fail: () => wx.showToast({ title: `暂不支持直接预览 ${name || '该格式'}`, icon: 'none' }),
          });
        } else {
          wx.showToast({ title: '文件下载失败', icon: 'none' });
        }
      },
      fail: () => {
        wx.hideLoading();
        wx.showToast({ title: '无法下载该文件', icon: 'none' });
      },
    });
  },

  async onToggleChecklist(e) {
    const { itemid, done } = e.currentTarget.dataset;
    try {
      await api.toggleChecklist(this.data.taskId, itemid, !done);
      await this.loadDetail(false);
    } catch (err) {
      wx.showToast({ title: err.message || '操作失败', icon: 'none' });
    }
  },

  onNewChecklistInput(e) {
    this.setData({ newChecklistText: e.detail.value });
  },

  async onAddChecklist() {
    const text = this.data.newChecklistText.trim();
    if (!text) return;
    try {
      await api.addChecklist(this.data.taskId, text);
      this.setData({ newChecklistText: '' });
      await this.loadDetail(false);
    } catch (err) {
      wx.showToast({ title: err.message || '添加失败', icon: 'none' });
    }
  },

  async onDeleteChecklist(e) {
    const itemid = e.currentTarget.dataset.itemid;
    try {
      await api.deleteChecklist(this.data.taskId, itemid);
      await this.loadDetail(false);
    } catch (err) {
      wx.showToast({ title: err.message || '删除失败', icon: 'none' });
    }
  },

  onPickStatus(e) {
    this.setData({ updateStatus: e.currentTarget.dataset.key });
  },

  onUpdateTextInput(e) {
    this.setData({ updateText: e.detail.value });
  },

  onUpdateRemainingInput(e) {
    this.setData({ updateRemaining: e.detail.value });
  },

  onChooseUpdateImage() {
    wx.chooseMedia({
      count: 3,
      mediaType: ['image'],
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: async (res) => {
        this.setData({ uploading: true });
        try {
          const uploaded = [];
          for (const file of res.tempFiles) {
            const att = await api.uploadLocalFile(file.tempFilePath);
            uploaded.push(Object.assign({}, att, { isImage: true, fullUrl: api.resolveAssetUrl(att.url) }));
          }
          this.setData({
            pendingUploads: this.data.pendingUploads.concat(uploaded),
          });
        } catch (err) {
          wx.showToast({ title: err.message || '图片上传失败', icon: 'none' });
        } finally {
          this.setData({ uploading: false });
        }
      },
    });
  },

  onChooseUpdateFile() {
    wx.chooseMessageFile({
      count: 3,
      type: 'all',
      success: async (res) => {
        this.setData({ uploading: true });
        try {
          const uploaded = [];
          for (const file of res.tempFiles) {
            const att = await api.uploadLocalFile(file.path, file.name);
            uploaded.push(
              Object.assign({}, att, {
                isImage: fmt.isImageAttachment(att),
                fullUrl: api.resolveAssetUrl(att.url),
              })
            );
          }
          this.setData({
            pendingUploads: this.data.pendingUploads.concat(uploaded),
          });
        } catch (err) {
          wx.showToast({ title: err.message || '文件上传失败', icon: 'none' });
        } finally {
          this.setData({ uploading: false });
        }
      },
    });
  },

  onRemovePendingUpload(e) {
    const idx = e.currentTarget.dataset.idx;
    const list = this.data.pendingUploads.slice();
    list.splice(idx, 1);
    this.setData({ pendingUploads: list });
  },

  async onSubmitUpdate() {
    const { taskId, updateStatus, updateText, updateRemaining, pendingUploads } = this.data;
    this.setData({ submittingUpdate: true });
    try {
      await api.postUpdate(taskId, {
        status: updateStatus,
        text: updateText.trim(),
        remainingNote: updateRemaining.trim() ? updateRemaining.trim() : undefined,
        attachments: pendingUploads.map((a) => ({
          id: a.id,
          name: a.name,
          type: a.type,
          size: a.size,
          url: a.url,
        })),
      });
      this.setData({ updateText: '', updateRemaining: '', pendingUploads: [] });
      wx.showToast({ title: '进展已同步', icon: 'success' });
      await this.loadDetail(false);
    } catch (err) {
      wx.showToast({ title: err.message || '提交失败', icon: 'none' });
    } finally {
      this.setData({ submittingUpdate: false });
    }
  },

  onPickAnnType(e) {
    this.setData({ annType: e.currentTarget.dataset.key });
  },

  onAnnTextInput(e) {
    this.setData({ annText: e.detail.value });
  },

  async onSubmitAnnotation() {
    const text = this.data.annText.trim();
    if (!text) return;
    try {
      await api.postAnnotation(this.data.taskId, this.data.annType, text);
      this.setData({ annText: '' });
      wx.showToast({ title: '批注已发布', icon: 'success' });
      await this.loadDetail(false);
    } catch (err) {
      wx.showToast({ title: err.message || '发布失败', icon: 'none' });
    }
  },

  onCommentInput(e) {
    this.setData({ commentText: e.detail.value });
  },

  async onSubmitComment() {
    const text = this.data.commentText.trim();
    if (!text) return;
    try {
      await api.postComment(this.data.taskId, text);
      this.setData({ commentText: '' });
      await this.loadDetail(false);
    } catch (err) {
      wx.showToast({ title: err.message || '发送失败', icon: 'none' });
    }
  },

  onEditTask() {
    wx.navigateTo({ url: `/pages/task-form/task-form?id=${this.data.taskId}` });
  },

  onDeleteTask() {
    wx.showModal({
      title: '确认删除事项',
      content: `确定要删除「${this.data.task.title}」吗？删除后无法恢复。`,
      confirmColor: '#dc2626',
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.deleteTask(this.data.taskId);
          wx.showToast({ title: '已删除', icon: 'success' });
          setTimeout(() => wx.navigateBack(), 400);
        } catch (err) {
          wx.showToast({ title: err.message || '删除失败', icon: 'none' });
        }
      },
    });
  },
});
